//! Running a machine to a [`Target`], and turning an emulator error into the exit-1 error with its address.

use crate::cli::{Signal, Target};
use crate::errors::{Stop, usage};
use emu_core::EmuError;
use emu_devices::inputsignal::displayport_4k60;
use emu_machine::{Machine, PHASES, Phase, RunEnd, Session};

/// The emulator error with the machine's pc and icount at the stop.
pub fn stop(m: &Machine, error: EmuError) -> anyhow::Error {
    anyhow::Error::new(Stop { error, pc: Some(m.cpu.pc), icount: m.cpu.icount })
}

/// An emulator error from a core with no machine at hand (the 8051): exit 1, no address.
pub fn stop_plain(error: EmuError) -> anyhow::Error {
    anyhow::Error::new(Stop { error, pc: None, icount: 0 })
}

/// What a run did beyond moving the machine.
#[derive(Debug, Default)]
pub struct Outcome {
    /// For `--ticks`: why the session ended and the main-loop passes made.
    pub session: Option<(RunEnd, u64)>,
    /// The scheduled events that were applied.
    pub fired: Vec<emu_machine::events::Fired>,
}

/// True if a stop condition was given.
pub fn has_target(t: &Target) -> bool {
    t.steps.is_some() || t.until_pc.is_some() || t.ticks.is_some()
}

/// Runs to the target. A target-less call is a usage error (callers that have a default handle it first).
pub fn run_target(m: &mut Machine, t: &Target) -> anyhow::Result<Outcome> {
    if t.signal.is_some() && t.ticks.is_none() {
        return Err(usage("--signal needs --ticks"));
    }
    // clap drops the `requires` when `--steps` or `--until-pc` is given, and the file would then be ignored
    if (t.events.is_some() || t.source.is_some()) && t.ticks.is_none() {
        return Err(usage("--events and --source need --ticks"));
    }
    let schedule = t.events.as_deref().map(|p| crate::events_file::load(m, p)).transpose()?;
    let schedule = match t.source.as_deref() {
        Some(p) => Some(crate::source_cmd::schedule(m, p)?),
        None => schedule,
    };
    if let Some(n) = t.steps {
        m.step(n).map_err(|e| stop(m, e))?;
    } else if let Some(pc) = t.until_pc {
        m.run_until(&[pc], t.limit).map_err(|e| stop(m, e))?;
    } else if let Some(ticks) = t.ticks {
        return run_ticks(m, ticks, t, schedule.as_ref());
    } else {
        return Err(usage("give one of --steps, --until-pc, --ticks"));
    }
    Ok(Outcome::default())
}

fn run_ticks(
    m: &mut Machine,
    ticks: u32,
    t: &Target,
    schedule: Option<&emu_machine::events::Schedule>,
) -> anyhow::Result<Outcome> {
    if m.phase() != Phase::App {
        m.main_loop().and_then(|at| m.run_until(&[at], t.limit)).map_err(|e| stop(m, e))?;
    }
    let mut session = Session::attach(m, true).map_err(|e| stop(m, e))?;
    if let Some(Signal::Dp4k60) = t.signal {
        m.attach_signal(&displayport_4k60());
    }
    if let Some(schedule) = schedule {
        crate::events_file::attach(m, schedule)?;
    }
    let host = t.source.as_deref().map(crate::source_host::steps).transpose()?.unwrap_or_default();
    let ended = if host.is_empty() {
        session.run(m, ticks).map_err(|e| stop(m, e))
    } else {
        crate::source_host::run(m, &mut session, ticks, &host)
    };
    session.close(m);
    let end = ended?;
    if m.events_pending() > 0 {
        eprintln!("note: {} scheduled events were not reached before the run ended", m.events_pending());
    }
    Ok(Outcome { session: Some((end, session.passes)), fired: m.events_fired() })
}

/// Runs to the stage 2, prefix and application entries, returning `(name, icount, pc)` at each.
pub fn boot(m: &mut Machine) -> anyhow::Result<Vec<(&'static str, u64, u32)>> {
    let mut reached = Vec::new();
    for phase in PHASES {
        m.run_to_phase(phase).map_err(|e| stop(m, e))?;
        reached.push((phase.name(), m.cpu.icount, m.cpu.pc));
    }
    Ok(reached)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn no_target_is_usage() {
        assert!(!has_target(&Target::default()));
    }
}
