//! `guess-probe`: which of the emulator's assumptions do the Dell results depend on? Each case changes one assumption
//! (a reset value, a fixed read, a device behaviour, a model constant), reruns the scenarios and compares what the
//! firmware did with the unchanged run. Emulator only, in memory only. Protected registers are never perturbed.
//!
//! `inventory` writes the baseline and the assumption list; `run` runs cases and writes one JSON line per case.

mod cases;
mod guard;
mod loader;
mod obs;
mod perturb;
mod scenario;
mod sweep;

use clap::{Parser, ValueEnum};
use std::path::PathBuf;

#[derive(Clone, Copy, ValueEnum, PartialEq, Eq)]
pub(crate) enum Mode {
    /// Baseline, determinism check and the assumption list.
    Inventory,
    /// All cases (or the ones matching `--filter`).
    Run,
    /// Every case and every narrower case against the two images up to the stage 2 CRC verdict only (cheap).
    Crc,
}

#[derive(Parser)]
struct Args {
    mode: Mode,
    /// Repository root (the dump, the loader manifests and modules are read below it).
    #[arg(long)]
    repo: PathBuf,
    /// Output file (JSON lines).
    #[arg(long)]
    out: PathBuf,
    #[arg(long, default_value_t = 4)]
    jobs: usize,
    /// Exactly these case ids (comma separated), at any depth.
    #[arg(long, default_value = "")]
    filter: String,
    /// Registers missing from the strict table read the latch instead of stopping the run (follows a new path).
    #[arg(long)]
    learn: bool,
}

fn main() -> anyhow::Result<()> {
    let args = Args::parse();
    let mut world = scenario::World::new(&args.repo)?;
    world.learn = args.learn;
    match args.mode {
        Mode::Inventory => sweep::inventory(&world, &args.out),
        Mode::Run => sweep::run(&world, &args.out, args.jobs, &args.filter),
        Mode::Crc => sweep::crc(&world, &args.out, args.jobs),
    }
}
