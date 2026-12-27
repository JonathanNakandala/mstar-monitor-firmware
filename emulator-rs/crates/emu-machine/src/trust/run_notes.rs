//! What the emulator made up that is not a single load: hooked routines, RAM it writes itself, and run-wide facts.

use super::access::Ram;
use crate::board::{Effect, Mode};
use crate::machine::Machine;
use serde_json::{Value, json};
use std::collections::BTreeMap;

/// `(role, what the emulator does there)` for a hooked address.
fn hook_at(m: &Machine, address: u32) -> Option<(String, &'static str, &'static str)> {
    let h = &m.board().hooks;
    let known = [
        (h.delay_busy, "delay_busy", "skipped: returns at once", "U"),
        (h.delay_ms, "delay_ms", "skipped: only the tick word advances", "U"),
        (h.assert_trap, "assert", "stops the run", "I"),
        (h.standby, "standby", "returns at once in a session, so the run goes on", "U"),
        (h.pm_read, "pm_read", "PM bytes (key, fixed list, DDC) answered by the emulator", "I"),
    ];
    if let Some((_, role, effect, grade)) = known.iter().find(|k| k.0 == Some(address)) {
        return Some(((*role).to_owned(), effect, grade));
    }
    let quirk = m.board().quirks.iter().find(|q| q.patch.as_ref().is_some_and(|p| p.at == address))?;
    Some((format!("quirk {}", quirk.id), "board quirk changes emulated RAM here", "U"))
}

pub(super) fn hooked_calls(m: &Machine, calls: &BTreeMap<u32, (u64, bool)>) -> Vec<Value> {
    calls
        .iter()
        .filter_map(|(target, (count, _))| {
            let (role, effect, grade) = hook_at(m, *target)?;
            Some(json!({"target": target, "role": role, "effect": effect, "count": count, "grade": grade}))
        })
        .collect()
}

/// The RAM words the emulator itself writes, by word address.
fn written_by_emulator(m: &Machine) -> BTreeMap<u32, String> {
    let mut out = BTreeMap::new();
    if let Some(t) = m.board().interrupt.tick_word {
        out.insert(t & !3, "the tick word: virtual time, advanced by delay skips and a fixed rate".to_owned());
    }
    for q in &m.board().quirks {
        if let Some(p) = &q.patch {
            out.insert(p.target & !3, format!("changed by board quirk {}", q.id));
        }
    }
    let fired: Vec<String> = m.events_fired().into_iter().map(|f| f.event).collect();
    for (name, def) in &m.board().events.events {
        if !fired.contains(name) {
            continue;
        }
        for c in &def.effects {
            if let Effect::Write { address, width, mode: Mode::Once, .. } = c.effect
                && address < 0xA000_0000
            {
                for a in (address..address.saturating_add(u32::from(width))).step_by(1) {
                    out.insert(a & !3, format!("written by event {name} ({})", c.reads));
                }
            }
        }
    }
    out
}

pub(super) fn ram_reads(m: &Machine, ram: &BTreeMap<u32, Ram>) -> Vec<Value> {
    let ours = written_by_emulator(m);
    ram.iter()
        .filter_map(|(address, r)| {
            let why = if let Some(w) = ours.get(address) {
                w.clone()
            } else if let Some(from) = r.mark {
                format!("derived from the assumed register read {from:#010x}")
            } else if r.fill {
                "equals the untouched-RAM fill 0x5a.. (heuristic: maybe never written)".to_owned()
            } else {
                return None;
            };
            Some(json!({"address": address, "pc": r.pc, "count": r.count, "why": why}))
        })
        .collect()
}

/// Run-wide facts.
pub(super) fn run(m: &Machine) -> Vec<String> {
    let mut out = vec![format!(
        "board profile {}: {} fixed register constants; status {}",
        m.board().id,
        m.board().fixed_reads.len(),
        m.board().statuses.iter().map(|(k, v)| format!("{k}={}", v.word())).collect::<Vec<_>>().join(" ")
    )];
    let regs = m.regs.borrow();
    out.push(format!(
        "{} register addresses were read before anything wrote them (whole run since power-on)",
        regs.read_before_write().len()
    ));
    drop(regs);
    out.push(format!("{} stock delay calls skipped", m.skipped_delays()));
    out.push(format!(
        "virtual time: {} instructions per tick; the only interrupt is the tick unless the controller is on",
        m.board().interrupt.instructions_per_tick
    ));
    out.push(match m.eeprom_data() {
        None => "no EEPROM attached: the settings bus reads as stuck low".to_owned(),
        Some(d) if d.iter().all(|b| *b == 0xFF) => "synthetic EEPROM: blank (erased), not your monitor's".to_owned(),
        Some(_) => "EEPROM contents supplied by the run (file or settings profile), not read by the emulator from a \
                    monitor"
            .to_owned(),
    });
    let signal = m.signal_rows.len();
    if signal > 0 {
        out.push(format!("{signal} synthetic input-signal register bytes attached"));
    }
    let fired: Vec<String> = m.events_fired().into_iter().map(|f| f.event).collect();
    if !fired.is_empty() {
        out.push(format!("events applied: {}", fired.join(", ")));
    }
    if m.bridge.session {
        out.push("a session answers the PM key byte and the standby routine with hooks".to_owned());
    }
    if let Some(note) = &m.pm_note {
        out.push(format!("PM link: {note}"));
    }
    out.extend(m.quirk_log());
    for q in m.board().quirks.iter().filter(|q| q.patch.is_some()) {
        out.push(format!("board quirk {} is defined: {}", q.id, q.evidence));
    }
    let withheld = m.dma_log().iter().filter(|e| format!("{e:?}").contains("kind: 0")).count();
    if withheld > 0 {
        out.push(format!("{withheld} DMA transfers were withheld (read as zeros)"));
    }
    let wild: u32 = m.wild_reads().iter().map(|w| w.1).sum();
    if wild > 0 {
        out.push(format!("{wild} loads from addresses with no memory were allowed"));
    }
    out
}
