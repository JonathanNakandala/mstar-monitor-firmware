//! `trust`: the opt-in trust report of `emu-machine` (`docs/trust_report.md`). Nothing is attached until `start`.

use crate::loaded::Loaded;
use crate::proto::{Args, Failure, Reply};
use emu_machine::TrustConfig;
use serde_json::json;

impl Loaded {
    /// The opt-in observers: `stack`, `trust` and the `effects` record of the `load` field.
    pub(crate) fn observer_op(&mut self, op: &str, a: &Args) -> Reply {
        match op {
            "trust" => self.trust_op(a),
            "effects" => self.m.effects_json().ok_or_else(|| Failure::bad("load had no effects field")),
            _ => self.stack_op(a),
        }
    }

    /// `trust`: `action` `start` (with `ranges`), `report` or `stop` (the last report, and the recorder is removed).
    pub fn trust_op(&mut self, a: &Args) -> Reply {
        let report = match a.str("action")? {
            "start" => {
                let config = TrustConfig { ranges: crate::stackops::ranges(a.opt_value("ranges"))? };
                self.m.start_trust(config).map_err(|e| Failure::bad(e.to_string()))?;
                return Ok(json!({}));
            }
            "report" => self.m.trust_report(),
            "stop" => self.m.stop_trust(),
            o => return Err(Failure::bad(format!("action: {o:?} is not start, report or stop"))),
        };
        report
            .map(|r| json!({"report": r.to_json(), "text": r.text()}))
            .ok_or_else(|| Failure::bad("no trust report: send trust start first"))
    }
}
