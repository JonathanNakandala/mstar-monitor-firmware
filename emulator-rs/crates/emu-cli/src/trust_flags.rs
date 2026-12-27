//! `--trust LO:HI`: the opt-in trust report (`docs/trust_report.md`). Without the flag nothing is attached.

use crate::errors::usage;
use anyhow::Context;
use clap::Args;
use emu_machine::{Machine, TrustConfig};
use std::path::PathBuf;

/// The flags of `emu run` and `emu call`.
#[derive(Args, Debug, Clone, Default)]
pub struct TrustArgs {
    /// Say which modelled or guessed hardware the code at `LO:HI` relied on (repeatable). See
    /// `emulator-rs/docs/trust_report.md`.
    #[arg(long, value_name = "LO:HI")]
    pub trust: Vec<String>,
    /// Also write the result as JSON to this file.
    #[arg(long, value_name = "FILE", requires = "trust")]
    pub trust_json: Option<PathBuf>,
}

/// The ranges of `--trust`, `None` without the flag.
pub fn config(items: &[String]) -> anyhow::Result<Option<TrustConfig>> {
    if items.is_empty() {
        return Ok(None);
    }
    TrustConfig::parse(items).map(Some).map_err(|e| usage(e.to_string()))
}

impl TrustArgs {
    /// Attaches the recorder if asked for.
    pub fn attach(&self, m: &mut Machine) -> anyhow::Result<()> {
        if let Some(c) = config(&self.trust)? {
            m.start_trust(c).map_err(|e| usage(e.to_string()))?;
        }
        Ok(())
    }

    /// Prints the report (also after a run that stopped) and writes the JSON file.
    pub fn finish(&self, m: &mut Machine) -> anyhow::Result<()> {
        let Some(report) = m.stop_trust() else { return Ok(()) };
        print!("{}", report.text());
        if let Some(path) = &self.trust_json {
            std::fs::write(path, format!("{}\n", report.to_json()))
                .with_context(|| format!("writing {}", path.display()))?;
        }
        Ok(())
    }
}
