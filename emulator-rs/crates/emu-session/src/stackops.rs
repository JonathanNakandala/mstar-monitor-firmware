//! `stack`: the opt-in stack monitor of `emu-machine` (`docs/stack_monitor.md`). Nothing is attached until `start`.

use crate::loaded::Loaded;
use crate::proto::{Args, Failure, Reply};
use emu_machine::StackConfig;
use serde_json::{Value, json};

/// Code ranges at most.
const MAX_RANGES: usize = 64;

pub(crate) fn ranges(v: Option<&Value>) -> Result<Vec<(u32, u32)>, Failure> {
    let bad = || Failure::bad(format!("ranges: expected at most {MAX_RANGES} pairs [lo, hi] with lo < hi"));
    let Some(v) = v else { return Ok(Vec::new()) };
    let list = v.as_array().filter(|a| a.len() <= MAX_RANGES).ok_or_else(bad)?;
    let number = |v: &Value| {
        let text = || v.as_str().and_then(|s| u32::from_str_radix(s.strip_prefix("0x")?, 16).ok());
        v.as_u64().and_then(|n| u32::try_from(n).ok()).or_else(text)
    };
    list.iter()
        .map(|pair| match pair.as_array().map(Vec::as_slice) {
            Some([lo, hi]) => number(lo).zip(number(hi)).filter(|(lo, hi)| lo < hi).ok_or_else(bad),
            _ => Err(bad()),
        })
        .collect()
}

impl Loaded {
    /// `stack`: `action` `start` (optional `ranges`), `report` or `stop` (the last report, and the monitor is removed).
    pub fn stack_op(&mut self, a: &Args) -> Reply {
        let report = match a.str("action")? {
            "start" => {
                let mut config = StackConfig::for_board(self.m.board());
                config.ranges = ranges(a.opt_value("ranges"))?;
                let bounds = !config.regions.is_empty();
                self.m.start_stack_monitor(config);
                return Ok(json!({"bounds_known": bounds}));
            }
            "report" => self.m.stack_report(),
            "stop" => self.m.stop_stack_monitor(),
            o => return Err(Failure::bad(format!("action: {o:?} is not start, report or stop"))),
        };
        report.map(|r| r.to_json()).ok_or_else(|| Failure::bad("no stack monitor: send stack start first"))
    }
}
