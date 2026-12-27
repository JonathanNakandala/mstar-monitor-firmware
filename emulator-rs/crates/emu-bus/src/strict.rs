//! Strict mode: stop on any register the model has no stated assumption for.

use crate::RegBits;
use crate::table::{Kind, StrictTable};
use crate::xc::LatchView;
use emu_core::{Addr, EmuError, EmuResult};
use std::collections::BTreeMap;

/// The table, the learn switch and the record of what was touched.
#[derive(Clone, Debug)]
pub struct StrictMode {
    table: StrictTable,
    learn: bool,
    used: BTreeMap<u32, (bool, bool)>,
    /// Front filter of `used`: set once the access is recorded, so a repeat is a bit test.
    seen_read: RegBits,
    seen_write: RegBits,
}

impl StrictMode {
    /// Strict mode over `table`; with `learn` an unknown access is added to the table instead of failing.
    #[must_use]
    pub fn new(mut table: StrictTable, learn: bool) -> Self {
        table.reset_fast();
        Self { table, learn, used: BTreeMap::new(), seen_read: RegBits::default(), seen_write: RegBits::default() }
    }

    /// The table (grows in learn mode).
    #[must_use]
    pub fn table(&self) -> &StrictTable {
        &self.table
    }

    /// The table, mutable (the DDC host adds the registers a host-chosen read touches and takes them out again).
    pub fn table_mut(&mut self) -> &mut StrictTable {
        &mut self.table
    }

    /// Forgets that `addr` was touched.
    pub fn forget(&mut self, addr: u32) {
        self.used.remove(&addr);
        if let Some(i) = RegBits::index(addr) {
            self.seen_read.clear(i);
            self.seen_write.clear(i);
        }
        self.table.clear_fast(addr);
    }

    /// True if [`StrictMode::note`] would record nothing new and allow the access: the caller may skip it.
    #[inline]
    #[must_use]
    pub fn is_fast(&self, addr: u32, kind: Kind) -> bool {
        self.table.fast(addr, kind)
    }

    /// Called after `note` allowed an access of a plain, non-special register: if it is recorded and its allowance
    /// is lasting, later accesses of that kind at `addr` skip `note` ([`StrictMode::is_fast`]). Undone by `forget`, by
    /// removing the table entry and by [`StrictMode::reset_fast`].
    pub fn mark_fast(&mut self, addr: u32, kind: Kind) {
        let seen = match kind {
            Kind::Read => &self.seen_read,
            Kind::Write => &self.seen_write,
        };
        if RegBits::index(addr).is_some_and(|i| seen.get(i)) {
            self.table.set_fast(addr, kind);
        }
    }

    /// Drops every fast mark (the set of special or rule-claimed addresses changed).
    pub fn reset_fast(&mut self) {
        self.table.reset_fast();
    }

    /// Whether an unknown register is learned instead of stopping the run.
    #[must_use]
    pub fn learn(&self) -> bool {
        self.learn
    }

    /// Addresses touched so far, with whether each was read and written.
    #[must_use]
    pub fn used(&self) -> &BTreeMap<u32, (bool, bool)> {
        &self.used
    }

    /// Records the access and decides whether it is allowed. `special` addresses (those with a behaviour rule) are
    /// always allowed.
    ///
    /// # Errors
    /// [`EmuError::UnknownRegister`] when the address is neither special, in the table for `kind`, nor in a documented
    /// range, and learn mode is off.
    pub fn note(&mut self, addr: u32, kind: Kind, special: bool, latch: &dyn LatchView, phase: &str) -> EmuResult<()> {
        let bit = RegBits::index(addr);
        let filter = match kind {
            Kind::Read => &mut self.seen_read,
            Kind::Write => &mut self.seen_write,
        };
        if !bit.is_some_and(|i| filter.get(i)) {
            if let Some(i) = bit {
                filter.set(i);
            }
            let seen = self.used.entry(addr).or_default();
            match kind {
                Kind::Read => seen.0 = true,
                Kind::Write => seen.1 = true,
            }
        }
        if special || self.table.allows_cached(addr, kind, latch.subbank()) {
            return Ok(());
        }
        if !self.learn {
            return Err(EmuError::UnknownRegister(Addr::new(addr)));
        }
        self.table.learn(addr, kind, phase);
        Ok(())
    }
}
