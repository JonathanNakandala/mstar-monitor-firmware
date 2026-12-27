//! Register learn mode as a library feature.
//!
//! In learn mode a register access that the strict table does not allow (and no documented range or rule claims) is
//! recorded in the table, merged with what is there (`access` gains the kind, `phase` stays the first toucher's), and
//! the run goes on; the value read is what the latch holds, 0 for a byte nothing wrote, as in the reference emulator (it has no
//! separate value table: the "value" of a learned register is the latch default). Off by default: [`Machine::from_flash`]
//! is strict. Deterministic: the table is a sorted map, nothing depends on time or addresses.

use crate::boot::registers_path;
use crate::machine::Machine;
use crate::regtable::TableRow;
use emu_bus::StrictTable;
use emu_core::EmuResult;

impl Machine {
    /// A machine in learn mode with an EMPTY table (the documented ranges and rules still apply), as the Python learning
    /// lab starts. Every register the run touches ends up in [`Machine::learned_rows`].
    ///
    /// # Errors
    /// `InvalidImage` if the image is not 16 MiB.
    pub fn with_learning(image: &[u8]) -> EmuResult<Self> {
        Self::with_table(image, StrictTable::load("")?, true)
    }

    /// A machine in learn mode that starts from the committed `registers.json` (see [`registers_path`]): only registers
    /// the file does not list are learned.
    ///
    /// # Errors
    /// `InvalidImage` if the image is not 16 MiB or the table cannot be found or parsed.
    pub fn with_learning_from_registers(image: &[u8]) -> EmuResult<Self> {
        let path = registers_path().ok_or_else(|| {
            emu_core::EmuError::InvalidImage("registers.json not found (set EMU_REGISTERS_JSON)".into())
        })?;
        Self::with_table(image, StrictTable::load_file(&path)?, true)
    }

    /// Whether an unknown register is recorded instead of stopping the run.
    #[must_use]
    pub fn is_learning(&self) -> bool {
        self.regs.borrow().strict().learn()
    }

    /// The table rows as the `registers.json` writer wants them: [`Machine::table_rows`] with `assumed_zero` also set
    /// for every register read before anything wrote it.
    #[must_use]
    pub fn learned_rows(&self) -> Vec<TableRow> {
        let never_written = self.read_before_write();
        let mut rows = self.table_rows();
        for r in &mut rows {
            r.assumed_zero |= never_written.contains(&r.address);
        }
        rows
    }

    /// Every register address touched so far with whether it was read and written, ascending.
    #[must_use]
    pub fn used_registers(&self) -> Vec<(u32, bool, bool)> {
        self.regs.borrow().strict().used().iter().map(|(a, (r, w))| (*a, *r, *w)).collect()
    }
}
