//! A memo of decoded instructions for the single-step path (`Cpu::step`).
//!
//! The decoder is a pure function of the address and the instruction bytes, so the table is keyed by both: the bytes
//! are read from memory on every step and compared with the key, which means no invalidation protocol is needed (a
//! store into code, an overlay or bank switch and a loaded module all change the bytes read, hence the key). A hit
//! returns the `Decoded` that a fresh decode would build. The table is per thread and shared by every [`crate::Cpu`]
//! on the thread, so a rung rig that makes one core per test vector keeps its decodes from vector to vector.

use crate::step::Decoded;
use std::cell::RefCell;
use std::rc::Rc;

/// Number of slots (a power of two).
const SLOTS: usize = 1 << 12;

type Slot = Option<Rc<Decoded>>;

thread_local! {
    static TABLE: RefCell<Vec<Slot>> = const { RefCell::new(Vec::new()) };
}

fn slot(pc: u32) -> usize {
    ((pc >> 1) as usize ^ (pc >> 13) as usize) & (SLOTS - 1)
}

/// The memoised decode of the four bytes `raw` (big-endian) at `pc`, if there is one.
pub(crate) fn lookup(pc: u32, raw: u32) -> Option<Rc<Decoded>> {
    TABLE.with(|t| {
        let t = t.borrow();
        let d = t.get(slot(pc))?.as_ref()?;
        (d.pc == pc && d.raw == raw).then(|| Rc::clone(d))
    })
}

/// Remembers a decode of four bytes (it evicts whatever shared the slot).
pub(crate) fn store(d: &Rc<Decoded>) {
    TABLE.with(|t| {
        let mut t = t.borrow_mut();
        if t.is_empty() {
            t.resize(SLOTS, None);
        }
        if let Some(place) = t.get_mut(slot(d.pc)) {
            *place = Some(Rc::clone(d));
        }
    });
}
