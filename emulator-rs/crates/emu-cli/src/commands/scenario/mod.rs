//! `emu scenario`: the HDMI and input rows of the spec on a booted machine. Emulator only.
//!
//! Output is stable: `list` is tab separated, `run` and
//! `sequence` print `key value` lines in a fixed order (or one JSON object with `--json`), `explain` prints the spec entry.
//! Exit codes: 0 the run completed, 1 the emulation stopped (strict stop, or any other stop; the report is still printed),
//! 2 usage (unknown row, bad arguments, unreadable input).

mod boot;
mod drive;
mod explain;
mod list;
mod observe;
mod report;
mod text;

use crate::cli_scenario::{ScenarioArgs, ScenarioCommand};

/// Runs the command.
pub fn run(a: &ScenarioArgs) -> anyhow::Result<u8> {
    match &a.command {
        ScenarioCommand::List(l) => list::run(l),
        ScenarioCommand::Run(r) => drive::run(&[r.row.as_str()], &r.opts, 14_000),
        ScenarioCommand::Sequence(s) => {
            let rows: Vec<&str> = s.rows.iter().map(String::as_str).collect();
            drive::run(&rows, &s.opts, 16_000)
        }
        ScenarioCommand::Explain(e) => explain::run(e),
    }
}
