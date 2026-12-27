//! `emu run --stack`: the opt-in stack monitor (`docs/stack_monitor.md`). Without the flag nothing is attached.

use crate::errors::usage;
use anyhow::Context;
use clap::Args;
use emu_machine::{Machine, StackConfig, StackRegion};
use std::path::PathBuf;

/// The flags.
#[derive(Args, Debug, Clone, Default)]
pub struct StackArgs {
    /// Watch the stack: deepest use, overflow and overwritten saved registers. Exit status 1 on a fault. See
    /// `emulator-rs/docs/stack_monitor.md`.
    #[arg(long, conflicts_with = "cache")]
    pub stack: bool,
    /// Check the functions at `LO:HI` more closely (repeatable), for example those of a patch.
    #[arg(long, value_name = "LO:HI", requires = "stack")]
    pub stack_range: Vec<String>,
    /// Where a stack is, `NAME=LO:HI` (repeatable), instead of the board's known ones.
    #[arg(long, value_name = "NAME=LO:HI", requires = "stack")]
    pub stack_region: Vec<String>,
    /// Also write the result as JSON to this file.
    #[arg(long, value_name = "FILE", requires = "stack")]
    pub stack_json: Option<PathBuf>,
}

fn pair(text: &str) -> anyhow::Result<(u32, u32)> {
    let number = |t: &str| {
        let t = t.replace('_', "");
        t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
    };
    text.split_once(':')
        .and_then(|(lo, hi)| Some((number(lo)?, number(hi)?)))
        .filter(|(lo, hi)| lo < hi)
        .ok_or_else(|| usage(format!("{text:?}: expected LO:HI with LO < HI")))
}

impl StackArgs {
    /// Attaches the monitor if asked for.
    pub fn attach(&self, m: &mut Machine) -> anyhow::Result<()> {
        if !self.stack {
            return Ok(());
        }
        let mut config = StackConfig::for_board(m.board());
        config.ranges = self.stack_range.iter().map(|t| pair(t)).collect::<anyhow::Result<_>>()?;
        if !self.stack_region.is_empty() {
            config.regions = self
                .stack_region
                .iter()
                .map(|t| {
                    let (name, range) =
                        t.split_once('=').ok_or_else(|| usage(format!("{t:?}: expected NAME=LO:HI")))?;
                    let (low, high) = pair(range)?;
                    Ok(StackRegion { name: name.to_owned(), low, high, exclusive: true, arm_pc: None })
                })
                .collect::<anyhow::Result<_>>()?;
        }
        if config.regions.is_empty() {
            eprintln!("emu: --stack: no stack bounds known for board {} (depth only)", m.board().id);
        }
        m.start_stack_monitor(config);
        Ok(())
    }

    /// Prints the report (also after a run that stopped); 1 if it holds a violation.
    pub fn finish(&self, m: &mut Machine) -> anyhow::Result<u8> {
        let Some(report) = m.stop_stack_monitor() else { return Ok(0) };
        print!("{}", report.text());
        if let Some(path) = &self.stack_json {
            std::fs::write(path, format!("{}\n", report.to_json()))
                .with_context(|| format!("writing {}", path.display()))?;
        }
        Ok(u8::from(report.violations() > 0))
    }
}
