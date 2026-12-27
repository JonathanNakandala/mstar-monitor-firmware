//! Capture for the second rule family: read-only hooks at the window geometry setter and the item focus setter, and a
//! log of what they saw. The rectangle is converted to left, right, top, bottom whatever the map's order. Nothing is written.

use crate::map::OsdMap;
use crate::mapgop::RectOrder;
use emu_aeon_exec::HookAction;
use emu_core::{Addr, EmuError, EmuResult};
use emu_machine::Machine;
use serde_json::{Value, json};
use std::cell::RefCell;
use std::rc::Rc;

/// Schema name of the exported log.
pub const SCHEMA: &str = "emu.osd.gop.log/1";

/// One logged event.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum GopEvent {
    /// A call of the window geometry setter: window type and the rectangle (left, right, top, bottom).
    Win {
        /// Window type argument.
        wtype: u32,
        /// Left, right, top, bottom.
        ltrb: [i32; 4],
    },
    /// A call of the item focus setter: item index, the item's cell position (column in byte 0 of its entry, row in byte 1), and
    /// whether the entry has a text handler (the word at offset 12).
    Item {
        /// Item index.
        index: u32,
        /// Cell column.
        col: u32,
        /// Cell row.
        row: u32,
        /// True if the entry names a handler (it shows text).
        text: bool,
    },
    /// A marker from the driver: label, UI state byte, focus byte.
    Mark {
        /// Text.
        label: String,
        /// UI state byte.
        ui: Option<u32>,
        /// Focus byte (the low byte of what the probe read).
        focus: Option<u32>,
    },
}

/// A shared handle on the log.
#[derive(Clone, Default)]
pub struct GopLog(Rc<RefCell<Vec<GopEvent>>>);

impl GopLog {
    /// Appends an event.
    pub fn push(&self, e: GopEvent) {
        self.0.borrow_mut().push(e);
    }

    /// A copy of all events.
    #[must_use]
    pub fn events(&self) -> Vec<GopEvent> {
        self.0.borrow().clone()
    }

    /// Events so far.
    #[must_use]
    pub fn len(&self) -> usize {
        self.0.borrow().len()
    }

    /// True if nothing was logged.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.0.borrow().is_empty()
    }

    /// Keeps the first `n` events (a state was loaded: the later ones belong to a future that did not happen).
    pub fn truncate(&self, n: usize) {
        self.0.borrow_mut().truncate(n);
    }

    /// A copy of the events from index `from` on.
    #[must_use]
    pub fn since(&self, from: usize) -> Vec<GopEvent> {
        self.0.borrow().get(from..).map(<[GopEvent]>::to_vec).unwrap_or_default()
    }
}

fn s16(v: u16) -> i32 {
    i32::from(v as i16)
}

/// Installs the geometry and focus hooks of a second-family map.
///
/// # Errors
/// A map of the first family, or a hook already installed at one of the addresses.
pub fn install(m: &mut Machine, map: &OsdMap) -> EmuResult<GopLog> {
    let gop = map.gop.ok_or_else(|| EmuError::InvalidArgument("the map is not a gop-windows map".into()))?;
    let focus = gop.focus.ok_or_else(|| EmuError::InvalidArgument("the map has no focus setter".into()))?;
    for pc in [map.draw, focus.pc] {
        if m.has_hook(pc) {
            return Err(EmuError::InvalidArgument(format!("a hook is already installed at {pc:#x}")));
        }
    }
    let log = GopLog::default();
    let (l, rect_reg, type_reg, order) = (log.clone(), map.draw_regs[3], gop.type_reg, gop.rect_order);
    m.cpu.add_hook(
        map.draw,
        Box::new(move |c, mem| {
            let mut r = [0u8; 8];
            if mem.fetch(Addr::new(c.r[rect_reg]), &mut r).is_ok() {
                let h = |i: usize| s16(u16::from_le_bytes([r[2 * i], r[2 * i + 1]]));
                let ltrb = match order {
                    RectOrder::Ltrb => [h(0), h(1), h(2), h(3)],
                    RectOrder::Xywh => [h(0), h(0) + h(2), h(1), h(1) + h(3)],
                };
                l.push(GopEvent::Win { wtype: c.r[type_reg], ltrb });
            }
            Ok(HookAction::Run)
        }),
    );
    let l = log.clone();
    m.cpu.add_hook(
        focus.pc,
        Box::new(move |c, mem| {
            let mut e = [0u8; 16];
            if mem.fetch(Addr::new(c.r[focus.entry_reg]), &mut e).is_ok() {
                let handler = u32::from_le_bytes([e[12], e[13], e[14], e[15]]);
                l.push(GopEvent::Item {
                    index: c.r[focus.index_reg],
                    col: u32::from(e[0]),
                    row: u32::from(e[1]),
                    text: handler != 0,
                });
            }
            Ok(HookAction::Run)
        }),
    );
    Ok(log)
}

/// Removes the hooks.
pub fn remove(m: &mut Machine, map: &OsdMap) {
    m.remove_hook(map.draw);
    if let Some(f) = map.gop.and_then(|g| g.focus) {
        m.remove_hook(f.pc);
    }
}

/// The log as JSON (positions and indices only: no text).
#[must_use]
pub fn to_json(board: &str, events: &[GopEvent]) -> Value {
    let list: Vec<Value> = events
        .iter()
        .map(|e| match e {
            GopEvent::Win { wtype, ltrb } => json!({"op": "win", "type": wtype, "ltrb": ltrb}),
            GopEvent::Item { index, col, row, text } => {
                json!({"op": "item", "index": index, "col": col, "row": row, "text": text})
            }
            GopEvent::Mark { label, ui, focus } => json!({"op": "mark", "label": label, "ui": ui, "focus": focus}),
        })
        .collect();
    json!({"schema": SCHEMA, "board": board, "entries": list})
}
