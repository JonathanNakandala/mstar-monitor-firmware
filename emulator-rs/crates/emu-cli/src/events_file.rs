//! `--events FILE` and `emu board events`: reading an `emu.events/1` schedule and listing a board's events.

use crate::errors::usage;
use crate::load::read_file;
use emu_machine::events::{Clock, Fired, Schedule};
use emu_machine::{Board, Effect, Machine};
use std::path::Path;

/// Reads the schedule file and checks it against the machine's board (so a typo fails before a boot of minutes).
pub fn load(m: &Machine, path: &Path) -> anyhow::Result<Schedule> {
    let text = String::from_utf8(read_file(path)?).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    Schedule::parse(&text, &m.board().id, &m.board().events).map_err(|e| usage(format!("{}: {e}", path.display())))
}

/// Attaches a checked schedule (its counts run from now).
pub fn attach(m: &mut Machine, schedule: &Schedule) -> anyhow::Result<()> {
    m.attach_events(schedule).map_err(|e| usage(e.to_string()))
}

/// One line per event that fired.
pub fn fired_lines(fired: &[Fired]) -> Vec<String> {
    fired
        .iter()
        .map(|f| {
            let unit = if f.clock == Clock::Ticks { "ticks" } else { "insns" };
            format!("event {} at {} {unit} (icount {})", f.event, f.at, f.icount)
        })
        .collect()
}

fn effect_text(e: &Effect) -> String {
    match e {
        Effect::Signal { attach, set } => format!("signal {} {set}", if *attach { "attach" } else { "detach" }),
        Effect::Write { address, value, width, mode, .. } => {
            format!("write {value:#x} ({width} B) at {address:#x}, {mode:?}")
        }
        Effect::Sequence { address, values, width, after, .. } => {
            format!("sequence of {} values ({width} B each, then {after:?}) at {address:#x}", values.len())
        }
        Effect::Release { address, width, .. } => format!("release {width} B at {address:#x}"),
        Effect::Key { op, value } => format!("key {op:?} {value:#x}"),
        Effect::Ddc(rx) => format!(
            "ddc message {:02x?} into the FIFO at xdata {:#x} read by {:#x}, status {:#x}, irq line {}",
            rx.payload, rx.fifo_base, rx.xdata_read, rx.irq_status.address, rx.spr_bit
        ),
        Effect::Irq { number, assert } => {
            format!("interrupt source {number:#x} {}", if *assert { "raised" } else { "lowered" })
        }
    }
}

/// The events of a board, one block each with its effects and the code each effect cites.
pub fn list(board: &Board) -> Vec<String> {
    let mut out = vec![format!("board {}: {} events", board.id, board.events.events.len())];
    if let Some(line) = inputs(board) {
        out.push(line);
    }
    for (name, def) in &board.events.events {
        out.push(format!("{name}: {}", def.what));
        for c in &def.effects {
            out.push(format!("    {}  [reads: {}]", effect_text(&c.effect), c.reads));
        }
    }
    out
}

/// One line naming the inputs the board's events cover: `key` (button presses and release), `source`, `cable`, `lane`
/// (link lock): the first word of the event name.
fn inputs(board: &Board) -> Option<String> {
    let mut groups: std::collections::BTreeMap<&str, Vec<&str>> = std::collections::BTreeMap::new();
    for name in board.events.events.keys() {
        groups.entry(name.split('_').next().unwrap_or(name)).or_default().push(name);
    }
    if groups.is_empty() {
        return None;
    }
    let parts: Vec<String> = groups.iter().map(|(g, names)| format!("{g}: {}", names.join(", "))).collect();
    Some(format!("inputs: {}", parts.join("; ")))
}
