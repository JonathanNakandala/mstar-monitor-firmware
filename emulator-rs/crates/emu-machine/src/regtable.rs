//! The strict register table from the outside: rows to read, entries to add or drop.

use crate::machine::Machine;
use emu_bus::{Access, Kind};
use emu_core::{EmuError, EmuResult};

/// One row of the strict register table.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TableRow {
    /// Register byte address.
    pub address: u32,
    /// The entry allows loads.
    pub read: bool,
    /// The entry allows stores.
    pub write: bool,
    /// Read before anything wrote it (`assumed_zero`).
    pub assumed_zero: bool,
    /// The boot phase that first touched it ("host" for a host-added entry).
    pub phase: String,
}

impl Machine {
    /// Every `registers.json` entry (plus the ones learn mode or a host added), ascending by address. The documented
    /// ranges are not rows.
    #[must_use]
    pub fn table_rows(&self) -> Vec<TableRow> {
        let regs = self.regs.borrow();
        let table = regs.strict().table();
        table
            .addresses()
            .filter_map(|address| {
                let e = table.get(address)?;
                Some(TableRow {
                    address,
                    read: e.access.allows(Kind::Read),
                    write: e.access.allows(Kind::Write),
                    assumed_zero: e.assumed_zero,
                    phase: e.phase.clone(),
                })
            })
            .collect()
    }

    /// The addresses a load may read although no region is there, ascending.
    #[must_use]
    pub fn wild_allowed(&self) -> Vec<u32> {
        let mut out = self.wild_allowed.clone();
        out.sort_unstable();
        out
    }

    /// How many times each allowed wild address was read, ascending by address.
    #[must_use]
    pub fn wild_reads(&self) -> Vec<(u32, u32)> {
        self.map.wild_reads().iter().map(|(a, n)| (*a, *n)).collect()
    }

    /// Adds an entry unless the table has one at `address`; true if added.
    ///
    /// # Errors
    /// `InvalidArgument` for an access text that is not r, w or rw.
    pub fn table_add_if_absent(&mut self, address: u32, access: &str, phase: &str) -> EmuResult<bool> {
        let access =
            Access::parse(access).ok_or_else(|| EmuError::InvalidArgument(format!("bad access text {access:?}")))?;
        Ok(self.regs.borrow_mut().strict_mut().table_mut().add_if_absent(address, access, phase))
    }

    /// Removes the entry at `address`; true if there was one.
    pub fn table_remove(&mut self, address: u32) -> bool {
        let mut regs = self.regs.borrow_mut();
        let had = regs.strict().table().get(address).is_some();
        regs.strict_mut().table_mut().remove(address);
        had
    }
}
