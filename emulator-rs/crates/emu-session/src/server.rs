//! The request loop: one line in, one line out, until `shutdown` or the end of input. A request that fails (or panics) is an
//! error line; the server goes on.

use crate::boot::{self, FIELDS};
use crate::loaded::Loaded;
use crate::policy::Scratch;
use crate::proto::{Args, COMPATIBLE, Failure, Reply, SCHEMA, response};
use emu_machine::events::EventState;
use emu_machine::{Settings, TrustConfig};
use serde_json::{Map, Value, json};
use std::io::{BufRead, Write};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::PathBuf;

/// The longest request line (inline documents are the large ones).
pub const MAX_LINE: usize = 4 << 20;

/// The ops, in the order `info` lists them.
pub const OPS: [&str; 34] = [
    "info",
    "load",
    "eeprom",
    "run",
    "key",
    "event",
    "events",
    "source",
    "state",
    "mark",
    "osd",
    "mem",
    "regs",
    "snapshot",
    "restore",
    "report",
    "unload",
    "shutdown",
    "run_until",
    "break",
    "watch",
    "counter",
    "trace",
    "drain",
    "write_mem",
    "flash",
    "host_read",
    "edid_change",
    "ddc",
    "expect",
    "stack",
    "trust",
    "dcache",
    "effects",
];

/// One server: the scratch directory, the cache directory and the machine, if one is loaded.
pub struct Server {
    scratch: Scratch,
    cache_dir: Option<PathBuf>,
    loaded: Option<Loaded>,
    settings: Option<Settings>,
    trust: Option<TrustConfig>,
}

impl Server {
    /// A server writing below `scratch`; `cache_dir` is the boot cache directory a request with `cache` may use (without
    /// it the cache is below the scratch directory).
    ///
    /// # Errors
    /// The scratch directory cannot be made.
    pub fn new(scratch: &std::path::Path, cache_dir: Option<PathBuf>) -> Result<Self, String> {
        Ok(Self { scratch: Scratch::new(scratch)?, cache_dir, loaded: None, settings: None, trust: None })
    }

    /// The saved settings every `load` without a `settings` field boots with (`--settings` of `emu serve` and `emu test`).
    #[must_use]
    pub fn with_settings(mut self, settings: Option<Settings>) -> Self {
        self.settings = settings;
        self
    }

    /// Starts a trust report over these ranges after every `load` (`--trust` of `emu serve` and `emu test`).
    #[must_use]
    pub fn with_trust(mut self, trust: Option<TrustConfig>) -> Self {
        self.trust = trust;
        self
    }

    /// The whole machine state of the loaded machine, for a caller that keeps more states than `snapshot` has slots.
    #[must_use]
    pub fn save_state(&self) -> Option<(Vec<u8>, EventState)> {
        self.loaded.as_ref().map(|l| (l.m.snapshot(), l.m.event_state()))
    }

    /// Puts a [`Server::save_state`] state back: a stop is cleared, marks and watches start from the state. For loads
    /// without an OSD capture (`osd` off), whose log this does not rewind.
    ///
    /// # Errors
    /// Nothing loaded, or a state the machine cannot take.
    pub fn load_state(&mut self, data: &[u8], events: &EventState) -> Result<(), String> {
        let l = self.loaded.as_mut().ok_or("nothing is loaded")?;
        l.m.set_event_state(events);
        l.m.restore(data).map_err(|e| e.to_string())?;
        l.halted = None;
        l.marks.clear();
        l.ring.borrow_mut().clear();
        l.watches.resync(&mut l.m);
        Ok(())
    }

    /// The addresses of the instructions of every block the loaded machine has entered (unsorted by block, may repeat).
    #[must_use]
    pub fn executed(&self) -> Vec<u32> {
        self.loaded.as_ref().map(|l| l.m.executed_keys().into_iter().map(|k| k.0).collect()).unwrap_or_default()
    }

    /// The main-loop address of the loaded board.
    #[must_use]
    pub fn main_loop(&self) -> Option<u32> {
        self.loaded.as_ref().and_then(|l| l.m.board().hooks.main_loop)
    }

    /// The `emu.trust/1` report of the loaded machine, if one is being recorded.
    #[must_use]
    pub fn trust_json(&mut self) -> Option<Value> {
        self.loaded.as_mut()?.m.trust_report().map(|r| r.to_json())
    }

    fn machine(&mut self) -> Result<&mut Loaded, Failure> {
        self.loaded.as_mut().ok_or_else(|| Failure::new("no_machine", "nothing is loaded: send load first"))
    }

    #[allow(clippy::too_many_lines)] // one arm per protocol op
    fn dispatch(&mut self, op: &str, map: &Map<String, Value>) -> Reply {
        let scratch = self.scratch.clone();
        let args = |allowed: &[&str]| Args::new(map, allowed);
        match op {
            "info" => {
                args(&[])?;
                Ok(
                    json!({"schema": SCHEMA, "compatible": [COMPATIBLE], "ops": &OPS[..], "loaded": self.loaded.is_some(),
                    "load_fields": FIELDS}),
                )
            }
            "load" => {
                let a = args(&FIELDS)?;
                let carried = self.loaded.take().and_then(|l| l.m.eeprom_data());
                let mut l = boot::load_with(&a, &scratch, self.cache_dir.as_ref(), self.settings.as_ref(), carried)?;
                if let Some(c) = &self.trust {
                    l.m.start_trust(c.clone()).map_err(|e| Failure::bad(e.to_string()))?;
                }
                let reply = l.info();
                self.loaded = Some(l);
                reply
            }
            "unload" | "shutdown" => {
                args(&[])?;
                self.loaded = None;
                Ok(json!({}))
            }
            "run" => self.machine()?.run(&args(&["ticks", "instructions"])?),
            "key" => self.machine()?.key(&args(&["key", "action", "hold", "gap"])?),
            "event" => self.machine()?.event(&args(&["name"])?),
            "events" => self.machine()?.events(&args(&["schedule"])?),
            "source" => self.machine()?.source(&args(&["file"])?),
            "state" => {
                args(&[])?;
                self.machine()?.state()
            }
            "mark" => self.machine()?.mark(&args(&["label"])?),
            "osd" => self.machine()?.osd(&args(&["png"])?, &scratch),
            "eeprom" => self.machine()?.eeprom(&args(&["path"])?, &scratch),
            "mem" => self.machine()?.mem(&args(&["address", "length"])?),
            "regs" => {
                args(&[])?;
                self.machine()?.regs()
            }
            "snapshot" => self.machine()?.snapshot(&args(&["name", "path"])?, &scratch),
            "restore" => self.machine()?.restore(&args(&["name", "path"])?, &scratch),
            "report" => self.machine()?.report(&args(&["why"])?),
            "run_until" => self.machine()?.run_until(&args(&["until", "ticks", "instructions"])?),
            "break" => self.machine()?.break_op(&args(&["action", "pc", "stop"])?),
            "watch" => self.machine()?.watch_op(&args(&["action", "address", "length", "kind", "stop", "watch"])?),
            "counter" => self.machine()?.counter_op(&args(&["action", "name", "address", "length"])?),
            "trace" => self.machine()?.trace(&args(&["capacity"])?),
            "drain" => self.machine()?.drain(&args(&["max"])?),
            "write_mem" => {
                self.machine()?.write_mem(&args(&["address", "hex", "expect_old", "pokes", "pokes_file"])?, &scratch)
            }
            "flash" => self.machine()?.flash(&args(&["partition", "offset", "length"])?),
            "host_read" => self.machine()?.host_read(&args(&["port", "blocks"])?),
            "edid_change" => self.machine()?.edid_change(&args(&["port", "preset"])?),
            "ddc" => self.machine()?.ddc(&args(&crate::ddcop::FIELDS)?),
            "expect" => self.machine()?.expect(&args(&crate::expect::FIELDS)?),
            "stack" | "trust" | "effects" => self.machine()?.observer_op(op, &args(&["action", "ranges"])?),
            "dcache" => self.machine()?.dcache_op(&args(&["action", "ranges"])?),
            other => Err(Failure::bad(format!("unknown op {other:?} (ops: {})", OPS.join(", ")))),
        }
    }

    /// Handles one request line: the response line, and whether to go on.
    pub fn handle(&mut self, line: &str) -> (String, bool) {
        let parsed: Result<Value, _> = serde_json::from_str(line);
        let Ok(Value::Object(map)) = parsed else {
            let why = "a request is one JSON object per line";
            return (response(&Value::Null, "", Err(Failure::bad(why))), true);
        };
        let id = map.get("id").cloned().unwrap_or(Value::Null);
        let Some(op) = map.get("op").and_then(Value::as_str) else {
            return (response(&id, "", Err(Failure::bad("op: required (a string)"))), true);
        };
        let op = op.to_owned();
        let reply = catch_unwind(AssertUnwindSafe(|| self.dispatch(&op, &map))).unwrap_or_else(|_| {
            if let Some(l) = self.loaded.as_mut() {
                l.halted = Some("internal error".into());
            }
            Err(Failure::new("internal", "the request panicked; the machine is marked stopped"))
        });
        let go = !(op == "shutdown" && reply.is_ok());
        (response(&id, &op, reply), go)
    }
}

/// Reads one line of at most [`MAX_LINE`] bytes; `Ok(None)` at the end of input. A longer line is skipped to its end and
/// reported as `Err(())` in the inner result.
fn read_line(r: &mut impl BufRead) -> std::io::Result<Option<Result<String, ()>>> {
    let mut buf = Vec::new();
    let n = std::io::Read::take(&mut *r, MAX_LINE as u64 + 1).read_until(b'\n', &mut buf)?;
    if n == 0 {
        return Ok(None);
    }
    if buf.len() > MAX_LINE && buf.last() != Some(&b'\n') {
        let mut skip = Vec::new();
        while r.read_until(b'\n', &mut skip)? > 0 && skip.last() != Some(&b'\n') {
            skip.clear();
        }
        return Ok(Some(Err(())));
    }
    Ok(Some(String::from_utf8(buf).map_err(|_| ())))
}

/// Serves `input` to `output` until `shutdown` or the end of input.
///
/// # Errors
/// Reading or writing the streams.
pub fn serve(server: &mut Server, input: &mut impl BufRead, output: &mut impl Write) -> std::io::Result<()> {
    while let Some(line) = read_line(input)? {
        let (text, go) = match line {
            Ok(l) if l.trim().is_empty() => continue,
            Ok(l) => server.handle(l.trim()),
            Err(()) => (response(&Value::Null, "", Err(Failure::bad("a line is UTF-8 text of at most 4 MiB"))), true),
        };
        writeln!(output, "{text}")?;
        output.flush()?;
        if !go {
            break;
        }
    }
    Ok(())
}
