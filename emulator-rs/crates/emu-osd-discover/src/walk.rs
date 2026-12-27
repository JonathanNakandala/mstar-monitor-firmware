//! Boot and the key walk: the machine comes from the snapshot cache (or a real boot), the source is plugged, the application
//! settles, an idle control window passes, then each key is tapped once and then twice in a row. A callback sees the machine
//! at the start, after the hold and at the end of each phase, so a probe can tag calls and a snapshot can diff memory.

use emu_keys::{Cmd, Driver, Probe};
use emu_machine::cache::{BootTarget, Cache};
use emu_machine::{Board, Decision, Machine, Phase as Boot, embedded};

/// Where in a phase the callback is called.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum At {
    /// Before the phase's first event.
    Start,
    /// After the key was held (not for idle phases).
    Held,
    /// After the key was released and the gap passed.
    End,
}

/// One phase of the walk.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Phase {
    /// Name (`idle1`, `key:menu`, `twice:menu`).
    pub label: String,
    /// True while a key is pressed in it.
    pub key: bool,
}

/// The walk's script.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Plan {
    /// The event that plugs a source, if the board has one.
    pub plug: Option<String>,
    /// Key names (`menu`, `raw_04`, ...); power last.
    pub keys: Vec<String>,
    /// Ticks to settle after the plug.
    pub settle: u32,
    /// Ticks of each of the two idle windows.
    pub idle: u32,
    /// Ticks a key is held.
    pub hold: u32,
    /// Ticks after the release.
    pub gap: u32,
}

impl Plan {
    /// The plan for a board: its own `source_plug_*` event and `key_press_*` events.
    #[must_use]
    pub fn for_board(m: &Machine) -> Self {
        let names: Vec<String> = m.board().events.names().iter().map(|s| (*s).to_owned()).collect();
        let plug = names.iter().find(|n| n.starts_with("source_plug_dp")).cloned();
        let mut keys: Vec<String> = names
            .iter()
            .filter_map(|n| n.strip_prefix("key_press_"))
            .filter(|k| *k != "power")
            .map(str::to_owned)
            .collect();
        if names.iter().any(|n| n == "key_press_power") {
            keys.push("power".into());
        }
        Self { plug, keys, settle: 9000, idle: 3000, hold: 4000, gap: 6000 }
    }

    /// The phases in order.
    #[must_use]
    pub fn phases(&self) -> Vec<Phase> {
        let p = |l: String, key| Phase { label: l, key };
        let mut v = vec![p("settle".into(), false), p("idle1".into(), false), p("idle2".into(), false)];
        v.extend(self.keys.iter().map(|k| p(format!("key:{k}"), true)));
        v.extend(self.keys.iter().filter(|k| *k != "power").map(|k| p(format!("twice:{k}"), true)));
        v
    }
}

/// A machine at the boot target and how it got there.
pub struct Booted {
    /// The machine.
    pub machine: Machine,
    /// Board id.
    pub board: String,
    /// True if the boot target was the first main-loop call (the key walk needs it).
    pub main_loop: bool,
    /// One line on the cache and the target.
    pub note: String,
}

/// Resolves the board (`id`, or detected from the image) and boots it: to the main loop if the profile has one, else to the
/// application entry (static stage only). `learn` boots for real (no cache) with unknown registers latched, not fatal.
///
/// # Errors
/// A text: no board matched, or the boot failed.
pub fn boot(flash: &[u8], id: Option<&str>, learn: bool) -> Result<Booted, String> {
    let board: Board = match id {
        Some(i) => Board::find(i).map_err(|e| e.to_string())?,
        None => match Board::detect_embedded(flash).map_err(|e| e.to_string())? {
            Decision::Matched(m) => embedded(&m.board).map_err(|e| e.to_string())?,
            Decision::Ambiguous(v) => return Err(format!("several profiles match: {}", v.join(", "))),
            Decision::Unknown(w) => return Err(format!("no board profile matches: {w}")),
        },
    };
    let main_loop = board.hooks.main_loop.is_some();
    let target = if main_loop { BootTarget::MAIN_LOOP } else { BootTarget::Phase(Boot::App) };
    if learn {
        let table = board.load_table().map_err(|e| e.to_string())?;
        let mut m = Machine::with_board(flash, table, true, board.clone()).map_err(|e| e.to_string())?;
        m.main_loop()
            .and_then(|at| m.run_until(&[at], emu_machine::BOOT_LIMIT))
            .map_err(|e| format!("learn-mode boot: {e}"))?;
        return Ok(Booted {
            board: board.id.clone(),
            machine: m,
            main_loop,
            note: "real boot in learn mode (unknown registers latched)".into(),
        });
    }
    let b = Cache::from_env()
        .boot(flash, &board, &target)
        .map_err(|e| format!("boot to {}: {e}", target.describe_short()))?;
    let note = format!("{} via {:?}", target.describe_short(), b.source);
    Ok(Booted { board: board.id.clone(), machine: b.machine, main_loop, note })
}

trait Short {
    fn describe_short(&self) -> &'static str;
}

impl Short for BootTarget {
    fn describe_short(&self) -> &'static str {
        match self {
            Self::MainLoop { .. } => "first main-loop call",
            Self::Phase(_) => "application entry",
            _ => "target",
        }
    }
}

fn run_cmd(d: &mut Driver, m: &mut Machine, c: &Cmd) -> Result<(), String> {
    d.exec(m, c, &mut |_| {}).map(drop).map_err(|e| e.to_string())
}

type OnPhase<'a> = &'a mut dyn FnMut(&mut Machine, u32, At);

fn phase(d: &mut Driver, m: &mut Machine, plan: &Plan, ph: &Phase, i: u32, on: OnPhase) -> Result<(), String> {
    if !ph.key {
        let ticks = if ph.label == "settle" { plan.settle } else { plan.idle };
        run_cmd(d, m, &Cmd::Wait(ticks))?;
        on(m, i, At::End);
        return Ok(());
    }
    let key = ph.label.split_once(':').map_or("", |x| x.1).to_owned();
    let times = if ph.label.starts_with("twice") { 2 } else { 1 };
    for _ in 0..times {
        run_cmd(d, m, &Cmd::Press(key.clone()))?;
        run_cmd(d, m, &Cmd::Wait(plan.hold))?;
        on(m, i, At::Held);
        run_cmd(d, m, &Cmd::Event("key_release_all".into()))?;
        run_cmd(d, m, &Cmd::Wait(plan.gap))?;
    }
    on(m, i, At::End);
    Ok(())
}

/// Runs the walk. `on(machine, phase index, at)` is called as described on [`At`]. An emulator error ends the walk early; the
/// phases done so far are in the callback's own state.
///
/// # Errors
/// The emulator's error text, with the phase it stopped in.
pub fn run(m: &mut Machine, plan: &Plan, on: &mut dyn FnMut(&mut Machine, u32, At)) -> Result<Vec<Phase>, String> {
    let phases = plan.phases();
    let mut d = Driver::start(m, Probe::default(), 2000).map_err(|e| e.to_string())?;
    let mut result = Ok(());
    if let Some(p) = &plan.plug {
        result = run_cmd(&mut d, m, &Cmd::Event(p.clone()));
    }
    for (i, ph) in phases.iter().enumerate() {
        if result.is_err() {
            break;
        }
        let i = i as u32;
        on(m, i, At::Start);
        result = phase(&mut d, m, plan, ph, i, on).map_err(|e| format!("{e} (in phase {})", ph.label));
    }
    d.close(m);
    result.map(|()| phases)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn phases_list_idle_then_single_then_double_taps() {
        let plan = Plan { plug: None, keys: vec!["menu".into(), "power".into()], settle: 1, idle: 1, hold: 1, gap: 1 };
        let labels: Vec<String> = plan.phases().into_iter().map(|p| p.label).collect();
        assert_eq!(labels, ["settle", "idle1", "idle2", "key:menu", "key:power", "twice:menu"]);
        assert_eq!(plan.phases().iter().filter(|p| p.key).count(), 3);
    }
}
