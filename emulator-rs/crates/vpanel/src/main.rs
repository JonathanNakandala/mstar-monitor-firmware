//! `vpanel`: run a source through the firmware and the panel model and export PNG, GIF and HTML.
#![allow(clippy::cast_precision_loss)]

use std::path::PathBuf;
use std::process::ExitCode;

use clap::Parser;
use vpanel::cli::Common;
use vpanel::export::Exporter;

/// Updates exported when neither `--frames` nor the source gives a length.
const DEFAULT_FRAMES: u64 = 240;

/// Virtual UP2718Q panel: firmware local dimming in the emulator plus modelled optics. A simulation, not a measurement.
#[derive(Parser, Debug)]
struct Cli {
    #[command(flatten)]
    common: Common,
    /// Output directory.
    #[arg(long)]
    out: PathBuf,
    /// Updates to run (60 per second of content) [default: one pass of the source; square 240].
    #[arg(long)]
    frames: Option<u64>,
    /// Keep every Nth update in the GIF and HTML (all go into metrics.csv).
    #[arg(long, default_value_t = 2)]
    every: u64,
    /// Also write each kept update as a PNG.
    #[arg(long)]
    png_frames: bool,
    /// Play the GIF and HTML this many times slower than real time.
    #[arg(long, default_value_t = 1)]
    slow: u64,
}

fn run(cli: &Cli) -> Result<(), String> {
    let mut session = cli.common.session()?;
    for line in session.provenance() {
        println!("{line}");
    }
    let limit = cli.frames.or_else(|| match (&cli.common.video, session.source_len()) {
        (Some(_), _) => None,
        (None, Some(n)) => Some(n),
        (None, None) => Some(DEFAULT_FRAMES),
    });
    let mut export = Exporter::new(&cli.out, cli.every, cli.png_frames)?;
    while limit.is_none_or(|n| session.times.updates < n) {
        let Some(update) = session.step()? else { break };
        export.add(&update)?;
    }
    let t = session.times;
    let per = |d: std::time::Duration| d.as_secs_f64() * 1000.0 / t.updates.max(1) as f64;
    let rate = format!(
        "RATE: {} UPDATES, {:.1} UPDATES/S SIMULATED (PER UPDATE: INPUT {:.1} MS, FIRMWARE {:.1} MS, RENDER {:.1} MS; {} INSTRUCTIONS PER UPDATE AND VARIANT)",
        t.updates,
        t.rate(),
        per(t.input),
        per(t.firmware),
        per(t.render),
        t.instructions / (t.updates * if cli.common.patch.is_some() { 2 } else { 1 }).max(1)
    );
    println!("{rate}");
    let mut notes = session.provenance().to_vec();
    notes.push(rate);
    let dir = export.finish(&notes, cli.slow)?;
    println!("wrote {}: panel.gif index.html last.png metrics.csv provenance.txt", dir.display());
    Ok(())
}

fn main() -> ExitCode {
    match run(&Cli::parse()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("vpanel: {e}");
            ExitCode::FAILURE
        }
    }
}
