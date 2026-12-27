//! `dcache`: the opt-in data-cache checker of `emu-machine` (`docs/dcache.md`). Nothing is attached until `start`.

use crate::loaded::Loaded;
use crate::proto::{Args, Failure, Reply};
use emu_machine::DcacheConfig;
use serde_json::json;

impl Loaded {
    /// `dcache`: `action` `start` (optional `ranges`: scanned-out DRAM), `report` or `stop` (the last report, and the
    /// checker is removed). The 2D engine cannot be added here: it has to be there from power-on (`emu run --dcache-ge`).
    pub fn dcache_op(&mut self, a: &Args) -> Reply {
        let report = match a.str("action")? {
            "start" => {
                let scanout = crate::stackops::ranges(a.opt_value("ranges"))?;
                self.m.start_dcache(DcacheConfig { scanout });
                return Ok(json!({}));
            }
            "report" => self.m.dcache_report(),
            "stop" => self.m.stop_dcache(),
            o => return Err(Failure::bad(format!("action: {o:?} is not start, report or stop"))),
        };
        report
            .map(|r| json!({"findings": r.findings.len(), "report": r.to_json(), "text": r.text()}))
            .ok_or_else(|| Failure::bad("no dcache checker: send dcache start first"))
    }
}
