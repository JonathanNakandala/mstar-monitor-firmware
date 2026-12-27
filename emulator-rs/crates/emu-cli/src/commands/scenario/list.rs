//! `emu scenario list`: one line per row of the spec.

use crate::cli_scenario::ListArgs;
use crate::errors::usage;
use emu_devices::scenario::{Options, Scenario, Spec};
use serde_json::json;

/// What `list` knows about one row.
pub struct RowInfo {
    pub id: String,
    pub status: String,
    pub applies_to: String,
    pub registers: Vec<String>,
    pub owned_bytes: usize,
}

/// The rows of the embedded spec, each with the bytes its plan owns (an overlay, timeline or switch row is counted on the
/// default base, as it would run).
pub fn rows(spec: &Spec) -> anyhow::Result<Vec<RowInfo>> {
    spec.scenarios
        .iter()
        .map(|row| {
            let scenario = Scenario::new(spec, &[row.id.as_str()], &Options::default())
                .map_err(|e| usage(format!("row {}: {e}", row.id)))?;
            Ok(RowInfo {
                id: row.id.clone(),
                status: row.status.clone(),
                applies_to: row.applies_to.clone(),
                registers: row.sets.iter().map(|s| s.reg.clone()).collect(),
                owned_bytes: scenario.plan().owned().len(),
            })
        })
        .collect()
}

/// Runs the command.
pub fn run(a: &ListArgs) -> anyhow::Result<u8> {
    let spec = Spec::embedded().map_err(|e| usage(format!("spec: {e}")))?;
    let rows = rows(&spec)?;
    if a.json {
        let list: Vec<_> = rows
            .iter()
            .map(|r| {
                json!({"id": r.id, "status": r.status, "applies_to": r.applies_to,
                       "registers": r.registers, "owned_bytes": r.owned_bytes})
            })
            .collect();
        println!("{}", json!({"spec_version": spec.version, "rows": list}));
        return Ok(0);
    }
    println!("# spec_version {}", spec.version);
    println!("# id\tstatus\towned_bytes\tregisters");
    for r in &rows {
        println!("{}\t{}\t{}\t{}", r.id, r.status, r.owned_bytes, r.registers.join(","));
    }
    Ok(0)
}
