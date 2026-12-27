//! State shared between the machine and the closures it installs as hooks.

use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::Rc;

/// The bridge read `(xdata address) -> byte`, between the hooks that answer it.
#[derive(Debug, Default)]
pub(crate) struct Bridge {
    /// XDATA address to byte: a received message.
    pub xdata: Rc<RefCell<BTreeMap<u32, u8>>>,
    /// A [`Session`](crate::Session) holds the hook on `hooks.pm_read`.
    pub session: bool,
}

/// Counters and logs the hooks write and the machine reads (single-threaded: `Rc` sharing, as `emu-bus`).
#[derive(Debug)]
pub(crate) struct Shared {
    pub skipped: Cell<u64>,
    /// Ticks added by skipped `delay_ms` calls.
    pub delayed: Cell<u64>,
    pub interrupts: Cell<u64>,
    pub milestones: RefCell<Vec<(String, u64)>>,
    pub flash_reads: RefCell<Vec<(u32, u32, u32)>>,
    pub phase: RefCell<String>,
    pub quirks: RefCell<Vec<String>>,
}

impl Shared {
    pub(crate) fn new() -> Self {
        Self {
            skipped: Cell::new(0),
            delayed: Cell::new(0),
            interrupts: Cell::new(0),
            milestones: RefCell::new(vec![("stage1".to_owned(), 0)]),
            flash_reads: RefCell::new(Vec::new()),
            phase: RefCell::new("stage1".to_owned()),
            quirks: RefCell::new(Vec::new()),
        }
    }
}
