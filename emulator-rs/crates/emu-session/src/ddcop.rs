//! The `ddc` op: one DDC/CI message to the emulated machine, its reply, what it did and whether that is what the request
//! expected (`docs/ddc_scenarios.md`). Offline: the message only ever reaches the emulator's `DdcHost`.
//!
//! A message that is not a read, a no-effect or a known opcode (classification) is refused unless `allow_writes`.

use crate::ddcexpect::reply_check;
use crate::ddcmsg::{Named, named};
use crate::loaded::{Loaded, MAX_TICKS, record_json};
use crate::proto::{Args, Failure, Reply, hex};
use emu_keys::Cmd;
use emu_machine::{BOOT_LIMIT, DdcHost, DdcMap, DdcReply};
use emu_source::{DdcKind, classify};
use serde_json::{Value, json};

/// The fields `ddc` takes.
pub(crate) const FIELDS: [&str; 12] = [
    "payload",
    "message",
    "frame",
    "allow_writes",
    "port",
    "passes",
    "after_ticks",
    "state",
    "observe",
    "expect_reply",
    "expect",
    "receiver",
];
/// The most payload bytes of one message (the receive buffer is 64 bytes a port).
const MAX_PAYLOAD: usize = 62;
const MAX_FRAME: usize = 64;

/// The message of a request: `payload` or `message`, or `frame` (the receiver buffer as it is).
fn message_of(a: &Args) -> Result<(Named, Option<Vec<u8>>), Failure> {
    let port = a.opt_u32("port")?;
    let limit = |v: Vec<u8>, max: usize, what: &str| {
        if v.is_empty() || v.len() > max {
            Err(Failure::bad(format!("{what}: 1 to {max} bytes of hex")))
        } else {
            Ok(v)
        }
    };
    let (given, text, frame) = (a.opt_hex("payload")?, a.opt_str("message")?, a.opt_hex("frame")?);
    let mut out = match (given, text, &frame) {
        (Some(p), None, None) => Named { payload: limit(p, MAX_PAYLOAD, "payload")?, port: 0 },
        (None, Some(t), None) => named(t).map_err(Failure::bad)?,
        (None, None, Some(f)) => {
            let f = limit(f.clone(), MAX_FRAME, "frame")?;
            // LEN data CK: what lies between is what the classification sees.
            Named { payload: f.get(1..f.len().saturating_sub(1)).unwrap_or_default().to_vec(), port: 0 }
        }
        _ => return Err(Failure::bad("give exactly one of payload, message or frame")),
    };
    if let Some(p) = port {
        if p > 3 {
            return Err(Failure::bad("port: 0 to 3"));
        }
        out.port = p;
    }
    Ok((out, frame))
}

impl Loaded {
    pub(crate) fn run_to_main_loop(&mut self) -> Result<(), Failure> {
        let top = self.m.main_loop().map_err(|e| Failure::new("emulator", e.to_string()))?;
        if self.m.cpu.pc != top
            && let Err(e) = self.m.run_until(&[top], BOOT_LIMIT)
        {
            return Err(self.fault(&e));
        }
        Ok(())
    }

    fn deliver(&mut self, m: &Named, frame: Option<&[u8]>, passes: u32) -> Result<DdcReply, Failure> {
        let map = DdcMap::for_run(self.m.board()).map_err(Failure::bad)?;
        self.run_to_main_loop()?;
        let mut host = DdcHost::with_map(&mut self.m, &[], map);
        let sent = match frame {
            Some(f) => host.send_frame(f, f, m.port, passes),
            None => host.send(&m.payload, m.port, passes),
        };
        self.hooks.reinstall(&mut self.m, &self.ring);
        self.look();
        sent.map_err(|e| self.fault(&e))
    }

    fn tap_ok(&mut self) -> Result<(), Failure> {
        self.drive(&[Cmd::Tap { key: "ok".into(), hold: 300, gap: 8000 }]).map(|_| ())
    }

    /// `state`: put the machine where the message is to arrive, through the firmware's own inputs.
    fn prepare(&mut self, state: &str) -> Result<(), Failure> {
        let steps: &[&str] = match state {
            "factory" => &["c0:11:03"],
            "hdr" => &["set:ea:fe01"],
            "session" => {
                // The request, then OK on "Allow application to access monitor?" (Yes is focused), then the poll.
                self.deliver(&named("sdk_session").map_err(Failure::bad)?, None, 2)?;
                self.tap_ok()?;
                &["sdk_poll"]
            }
            "menu" => {
                self.tap_ok()?;
                &[]
            }
            o => return Err(Failure::bad(format!("state: {o:?} is not factory, hdr, session or menu"))),
        };
        for s in steps {
            let m = named(s).map_err(Failure::bad)?;
            self.deliver(&m, None, 2)?;
        }
        Ok(())
    }

    /// The request is allowed (a read, or `allow_writes`) and its `state` is set up.
    fn admit(&mut self, a: &Args, payload: &[u8]) -> Result<(&'static str, String), Failure> {
        let class = classify(&self.m.board().id, payload);
        let allow = a.opt_bool("allow_writes")?.unwrap_or(false);
        if !class.is_safe() && !allow {
            return Err(Failure::new(
                "refused",
                format!(
                    "{}: can write on the monitor or is not known to be a read (set \"allow_writes\": true to send it to the emulated machine)",
                    class.why
                ),
            ));
        }
        for s in a.opt_value("state").and_then(Value::as_array).into_iter().flatten() {
            self.prepare(s.as_str().ok_or_else(|| Failure::bad("state: a list of names"))?)?;
        }
        let kind = match class.kind {
            DdcKind::Read => "read",
            DdcKind::NoEffect => "no_effect",
            DdcKind::Write => "write",
        };
        Ok((kind, class.why))
    }

    /// The `checks` of the request against the reply and the effects.
    fn checks(&self, a: &Args, reply: &DdcReply, effects: &Value, expects: &[Value]) -> Result<Vec<Value>, Failure> {
        let mut checks = Vec::new();
        if let Some(want) = a.opt_str("expect_reply")? {
            checks.push(reply_check(want, &hex(&reply.reply))?);
        }
        let recorded = self.m.effects_json().is_some();
        for e in expects {
            checks.push(self.effect_check(e, effects, recorded)?);
        }
        // A message the firmware could not finish never passes a scenario silently.
        if !checks.is_empty()
            && !matches!(reply.ended.as_str(), "replied" | "no reply")
            && !a.opt_bool("receiver")?.unwrap_or(false)
        {
            checks.push(json!({"name": "ended", "pass": false, "expected": "the message is handled",
                "actual": reply.ended}));
        }
        Ok(checks)
    }

    /// `ddc`: see `docs/ddc_scenarios.md`.
    pub fn ddc(&mut self, a: &Args) -> Reply {
        self.live()?;
        let (msg, frame) = message_of(a)?;
        let (kind, why) = self.admit(a, &msg.payload)?;
        let expects: Vec<Value> = match a.opt_value("expect") {
            None => Vec::new(),
            Some(Value::Array(l)) => l.clone(),
            Some(_) => return Err(Failure::bad("expect: a list")),
        };
        let passes = a.opt_u32("passes")?.unwrap_or(2);
        let after = a.opt_u32("after_ticks")?.unwrap_or(0);
        if !(1..=16).contains(&passes) || after > MAX_TICKS {
            return Err(Failure::bad(format!("passes is 1 to 16, after_ticks at most {MAX_TICKS}")));
        }
        let before = if a.opt_bool("observe")?.unwrap_or(false) || !expects.is_empty() {
            self.run_to_main_loop()?;
            Some(self.observe()?)
        } else {
            None
        };
        let reply = if a.opt_bool("receiver")?.unwrap_or(false) {
            self.deliver_irq(&msg.payload, frame.as_deref(), msg.port, passes)?
        } else {
            self.deliver(&msg, frame.as_deref(), passes)?
        };
        // A message the firmware did not finish leaves the machine mid-handler: time is not run on.
        if after > 0
            && (matches!(reply.ended.as_str(), "replied" | "no reply") || a.opt_bool("receiver")?.unwrap_or(false))
        {
            self.drive(&[Cmd::Wait(after)])?;
        }
        let mut out = json!({"kind": kind, "why": why, "sent": hex(&reply.sent), "port": msg.port,
            "ended": reply.ended, "reply": hex(&reply.reply), "hung_at": reply.hung_at,
            "record": record_json(&self.record()?)});
        let effects = match &before {
            Some(b) => b.diff(&self.observe()?),
            None => Value::Null,
        };
        let checks = self.checks(a, &reply, &effects, &expects)?;
        if let Some(o) = out.as_object_mut() {
            if !effects.is_null() {
                o.insert("effects".into(), effects);
            }
            if !checks.is_empty() {
                o.insert("checks".into(), Value::Array(checks));
            }
        }
        Ok(out)
    }
}
