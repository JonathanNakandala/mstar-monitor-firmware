//! One `emu serve` session in this process, and the checks: emulator stop, panic, a DDC handler that hangs, the main loop
//! not coming round, stack-monitor violations.

use crate::actions::Info;
use emu_session::Server;
use serde_json::{Value, json};
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::Instant;

/// Something wrong.
#[derive(Clone)]
pub(crate) struct Finding {
    pub kind: &'static str,
    pub signature: String,
    pub detail: String,
}

/// The request running now and since when, for the watchdog thread.
pub(crate) type Heartbeat = Arc<Mutex<(Instant, String)>>;

pub(crate) struct Harness {
    pub server: Server,
    pub load: Value,
    pub info: Info,
    pub stack: bool,
    pub refused: std::collections::BTreeMap<String, u64>,
    pub beat: Heartbeat,
    seen_violations: u64,
}

fn words(v: &Value) -> Vec<String> {
    v.as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_owned)).collect()).unwrap_or_default()
}

/// The message without its decimal counts, so the same stop on another path has the same signature.
fn normal(message: &str) -> String {
    let mut out = String::new();
    for word in message.split(' ') {
        let digits = word.trim_end_matches([';', ',', ':', ')']);
        let count = !digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit());
        out.push_str(if count { "N" } else { word });
        out.push(' ');
    }
    out.trim_end().chars().take(300).collect()
}

impl Harness {
    pub(crate) fn new(scratch: &Path, cache: &Path, image: &str, board: &str, stack: bool) -> Result<Self, String> {
        let load =
            json!({"op": "load", "image": image, "board": board, "cache": true, "osd": "off", "recorder_blocks": 64});
        let mut h = Self {
            server: Server::new(scratch, Some(cache.to_path_buf()))?,
            load,
            info: Info::default(),
            stack,
            refused: std::collections::BTreeMap::new(),
            beat: Arc::new(Mutex::new((Instant::now(), String::new()))),
            seen_violations: 0,
        };
        h.fresh()?;
        Ok(h)
    }

    /// Loads the machine again from the start.
    pub(crate) fn fresh(&mut self) -> Result<(), String> {
        let reply = self.raw(&self.load.clone());
        if reply["ok"] != true {
            return Err(format!("load: {}", reply["error"]));
        }
        let r = &reply["result"];
        let events: Vec<String> =
            words(&r["events"]).into_iter().filter(|e| !e.contains("hdcp") && !e.contains("mbox")).collect();
        self.info = Info { board: r["board"].as_str().unwrap_or_default().into(), keys: words(&r["keys"]), events };
        if self.stack {
            let reply = self.raw(&json!({"op": "stack", "action": "start"}));
            if reply["ok"] != true {
                return Err(format!("stack: {}", reply["error"]));
            }
        }
        self.seen_violations = 0;
        Ok(())
    }

    fn raw(&mut self, request: &Value) -> Value {
        let line = request.to_string();
        if let Ok(mut b) = self.beat.lock() {
            *b = (Instant::now(), line.clone());
        }
        let (text, _) = self.server.handle(&line);
        serde_json::from_str(&text).unwrap_or(Value::Null)
    }

    /// One request. A request the machine refuses (bad link rate and the like) is counted, not a finding.
    pub(crate) fn ask(&mut self, request: &Value) -> Result<Value, Finding> {
        let mut reply = self.raw(request);
        if reply["ok"] == true {
            let res = reply["result"].take();
            if let Some(at) = res.get("hung_at").filter(|v| !v.is_null()) {
                return Err(Finding { kind: "ddc-hang", signature: format!("hung at {at}"), detail: res.to_string() });
            }
            return Ok(res);
        }
        let code = reply["error"]["code"].as_str().unwrap_or("internal").to_owned();
        let message = reply["error"]["message"].as_str().unwrap_or_default().to_owned();
        if matches!(code.as_str(), "emulator" | "halted" | "internal") {
            let kind = if code == "internal" { "panic" } else { "stop" };
            let report = self.raw(&json!({"op": "report"}))["result"]["text"].as_str().unwrap_or_default().to_owned();
            return Err(Finding { kind, signature: normal(&message), detail: format!("{message}\n{report}") });
        }
        let key = format!("{}: {code}: {}", request["op"], message.chars().take(160).collect::<String>());
        *self.refused.entry(key).or_insert(0) += 1;
        Ok(Value::Null)
    }

    /// The UI state, page and focus now (empty on a board without them).
    pub(crate) fn screen(&mut self) -> String {
        let r = self.raw(&json!({"op": "state"}))["result"]["record"].take();
        format!("{} {} {}", r["ui"], r["page"], r["focus"])
    }

    pub(crate) fn icount(&mut self) -> u64 {
        self.raw(&json!({"op": "regs"}))["result"]["icount"].as_u64().unwrap_or(0)
    }

    /// The requests that ask the stock main loop to come round, after letting go of any key.
    pub(crate) fn liveness_ops(&self) -> Vec<Value> {
        let loop_at = self.server.main_loop();
        // the Samsung mode engine copies for about 115,000 ticks once, and drains a release for some hundreds
        let ticks = if self.info.board.starts_with("samsung") { 400_000 } else { 60_000 };
        vec![
            json!({"op": "key", "action": "up"}),
            json!({"op": "run", "ticks": 1000}),
            json!({"op": "run_until", "until": [{"kind": "pc", "address": loop_at}], "ticks": ticks}),
        ]
    }

    pub(crate) fn alive(&mut self) -> Result<(), Finding> {
        for op in self.liveness_ops() {
            let res = self.ask(&op)?;
            if op["op"] == "run_until" && !res.is_null() && res["reason"] != "predicate" {
                let pc = self.raw(&json!({"op": "regs"}))["result"]["pc"].as_u64().unwrap_or(0);
                let ui = &res["record"]["ui"];
                return Err(Finding {
                    kind: "no-main-loop",
                    signature: format!("ui={ui} pc-page={:#x}", pc >> 12),
                    detail: format!("pc {pc:#x}; {res}"),
                });
            }
        }
        Ok(())
    }

    pub(crate) fn stack_check(&mut self) -> Result<(), Finding> {
        if !self.stack {
            return Ok(());
        }
        let report = self.ask(&json!({"op": "stack", "action": "report"}))?;
        let count = report["violations"].as_u64().unwrap_or(0);
        if count <= self.seen_violations {
            return Ok(());
        }
        self.seen_violations = count;
        let mut sig: Vec<String> = report["findings"]
            .as_array()
            .into_iter()
            .flatten()
            .filter(|f| f["violation"] == true)
            .map(|f| format!("{}@{}", f["kind"].as_str().unwrap_or("?"), f["pc"]))
            .collect();
        sig.sort();
        sig.dedup();
        Err(Finding {
            kind: "stack",
            signature: sig.join(" "),
            detail: report.to_string().chars().take(8000).collect(),
        })
    }
}
