//! `emu run --dcache`: the opt-in data-cache checker (`docs/dcache.md`). Without the flag nothing is attached.

use crate::errors::usage;
use anyhow::Context;
use clap::Args;
use emu_machine::{DcacheConfig, Machine};
use std::path::PathBuf;

/// The flags.
#[derive(Args, Debug, Clone, Default)]
pub struct DcacheArgs {
    /// Look for a forgotten flush of the data cache around hardware accesses. Exit status 1 if one is found. See
    /// `emulator-rs/docs/dcache.md`.
    #[arg(long, conflicts_with = "cache")]
    pub dcache: bool,
    /// Check the drawing engine's reads and writes too.
    #[arg(long, requires = "dcache")]
    pub dcache_ge: bool,
    /// Memory `LO:HI` that is on the screen all the time (repeatable): data left unflushed there counts as a fault.
    #[arg(long, value_name = "LO:HI", requires = "dcache")]
    pub dcache_scanout: Vec<String>,
    /// Also write the result as JSON to this file.
    #[arg(long, value_name = "FILE", requires = "dcache")]
    pub dcache_json: Option<PathBuf>,
}

fn range(text: &str) -> anyhow::Result<(u32, u32)> {
    let number = |t: &str| {
        let t = t.replace('_', "");
        t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
    };
    text.split_once(':')
        .and_then(|(lo, hi)| Some((number(lo)?, number(hi)?)))
        .filter(|(lo, hi)| lo < hi)
        .ok_or_else(|| usage(format!("{text:?}: expected LO:HI with LO < HI")))
}

impl DcacheArgs {
    /// Attaches the checker if asked for.
    /// `engine_attached`: another flag (`--gfx-render`) has already put the 2D engine in.
    pub fn attach(&self, m: &mut Machine, engine_attached: bool) -> anyhow::Result<()> {
        if !self.dcache {
            return Ok(());
        }
        let scanout = self.dcache_scanout.iter().map(|t| range(t)).collect::<anyhow::Result<_>>()?;
        if self.dcache_ge && !engine_attached {
            m.attach_ge();
        }
        m.start_dcache(DcacheConfig { scanout });
        Ok(())
    }

    /// Prints the report (also after a run that stopped); 1 if it holds a finding.
    pub fn finish(&self, m: &mut Machine) -> anyhow::Result<u8> {
        let Some(report) = m.stop_dcache() else { return Ok(0) };
        print!("{}", report.text());
        if let Some(path) = &self.dcache_json {
            std::fs::write(path, format!("{}\n", report.to_json()))
                .with_context(|| format!("writing {}", path.display()))?;
        }
        Ok(u8::from(!report.findings.is_empty()))
    }
}
