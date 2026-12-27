//! `--cache` of `emu run` and `emu boot`: the boot to the target comes from the boot snapshot cache
//! (`docs/snapshot_cache.md`) when the options allow it. Off unless asked for: the default CLI always boots for real.
//! `None` from here means "use the normal path", which also reports any error with its stop address.

use crate::cli::{Image, Target};
use crate::exec::{Outcome, run_target};
use clap::Args;
use emu_machine::cache::{BootTarget, Cache, Source};
use emu_machine::{Machine, Phase};

/// The option.
#[derive(Args, Debug, Clone, Copy, Default)]
pub struct CacheFlag {
    /// Keep the started machine in `.emu-cache/` and continue from there next time. Not used with options that
    /// change the start, such as `--registers`, `--eeprom` or `--settings`. See
    /// `emulator-rs/docs/snapshot_cache.md`.
    #[arg(long)]
    pub cache: bool,
}

/// `emu boot`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name. Writes only with `--cache`, starts saved in `.emu-cache/`.")]
pub struct BootArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    #[command(flatten)]
    pub cache: CacheFlag,
}

/// One boot phase: name, icount at its entry, entry pc.
pub type PhaseLine = (&'static str, u64, u32);

fn boot(image: &Image, target: &BootTarget) -> Option<Machine> {
    let own = image.registers.is_some() || image.eeprom.is_some() || image.eeprom_blank || image.settings.is_some();
    if own || crate::timer_flag::on() {
        return None;
    }
    let (flash, board) = crate::load::flash_and_board(image).ok()?;
    let booted = Cache::from_env().boot(&flash, &board, target).ok()?;
    let how = match booted.source {
        Source::Restored => "restored from the cache",
        Source::Booted => "booted and stored",
        Source::Uncached => "booted (cache off or not writable)",
    };
    eprintln!("snapshot cache: {how}");
    crate::pm_flags::report(&booted.machine);
    Some(booted.machine)
}

/// `emu run` through the cache: the machine and what the run did, or `None` for the normal path.
pub fn run(image: &Image, t: &Target) -> anyhow::Result<Option<(Machine, Outcome)>> {
    let target = match (t.steps, t.until_pc, t.ticks) {
        (Some(n), None, None) if t.signal.is_none() => BootTarget::Steps(n),
        (None, Some(pc), None) if t.signal.is_none() => BootTarget::Pc { stops: vec![pc], limit: t.limit },
        (None, None, Some(_)) => BootTarget::MainLoop { limit: t.limit },
        _ => return Ok(None),
    };
    let Some(mut m) = boot(image, &target) else { return Ok(None) };
    if t.ticks.is_none() {
        return Ok(Some((m, Outcome::default())));
    }
    let outcome = run_target(&mut m, t)?; // the machine is at the main loop: only the session remains
    Ok(Some((m, outcome)))
}

/// `emu boot` through the cache: the lines `(phase, icount, entry pc)`, or `None` for the normal path.
pub fn boot_lines(image: &Image) -> Option<(Machine, Vec<PhaseLine>)> {
    let m = boot(image, &BootTarget::Phase(Phase::App))?;
    let mut lines = Vec::new();
    for phase in [Phase::Stage2, Phase::Prefix, Phase::App] {
        let (_, icount) = m.milestones().into_iter().find(|(name, _)| name == phase.name())?;
        lines.push((phase.name(), icount, m.board().phase_entry(phase)?));
    }
    Some((m, lines))
}
