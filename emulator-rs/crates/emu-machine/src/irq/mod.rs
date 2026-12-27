//! The `MStar` interrupt controller (RIU bank 0x1019), opt-in: nothing here acts until
//! [`Machine::enable_irq_controller`] is called (or an `irq` event is applied).
//!
//! Sources have a hardware number 0..128. A 32-source group is two 16-bit registers at RIU indices h and h+2
//! (byte address `0xA0200000 + 2 * index`):
//!
//! | numbers | mask (1 = masked) | status | first level |
//! |---|---|---|---|
//! | 0..32 | 0x1948 | 0x1958, FIQ: write the value back to acknowledge | PICSR bit 2 |
//! | 32..64 | 0x194c | 0x195c, FIQ | PICSR bit 2 |
//! | 64..96 | 0x1968 | 0x1978, IRQ: level, no acknowledge | PICSR bit 3 |
//! | 96..128 | 0x196c | 0x197c, IRQ | PICSR bit 3 |
//!
//! [C] Dell UP2718Q application: dispatchers 0x2deca5 (IRQ) and 0x2deda7 (FIQ), enable/disable 0x2debf5, the
//! first-level attach in 0x2defa6, handler table 0x48379c. The firmware's own dispatcher takes the source from the
//! status register and calls the handler; this model only holds the pending bits and raises the first-level line.
//! [I] status shows pending and unmasked sources only (the dispatcher does not apply the mask itself).
//! [I] a mask register nobody has written reads as masked; the reset value is [U].
//!
//! Pending bits are not part of a snapshot; a restore clears them.

mod port;

use crate::machine::Machine;
use emu_aeon_exec::spr::SR;
use emu_bus::LatchView;
use emu_core::{EmuError, EmuResult};
use std::cell::RefCell;
use std::rc::Rc;

/// Number of hardware sources.
pub const IRQ_SOURCES: u32 = 128;
const RIU: u32 = 0xA020_0000;
/// Mask register index of each 32-source group.
const MASK: [u32; 4] = [0x1948, 0x194C, 0x1968, 0x196C];
/// The first-level (PICMR/PICSR) line of the FIQ groups and of the IRQ groups.
const LINES: [(u32, u128); 2] = [(2, 0xFFFF_FFFF_FFFF_FFFF), (3, 0xFFFF_FFFF_FFFF_FFFF << 64)];
const PICMR: u16 = 0x4800;

/// Pending sources, and what the status registers read (pending and unmasked at the last update).
#[derive(Debug, Default)]
pub(crate) struct IrqState {
    pub(crate) pending: u128,
    pub(crate) shown: u128,
}

pub(crate) type IrqCell = Rc<RefCell<IrqState>>;

/// The source number of bit `bit` (0..32) of the status word at RIU index `status`, if it is a status register.
pub(crate) fn number_of(status_address: u32, value: u32) -> Option<u32> {
    let group = match status_address.checked_sub(RIU)? / 2 {
        0x1958 => 0,
        0x195C => 1,
        0x1978 => 2,
        0x197C => 3,
        _ => return None,
    };
    value.is_power_of_two().then(|| group * 32 + value.trailing_zeros())
}

fn bit(number: u32) -> EmuResult<u128> {
    if number < IRQ_SOURCES {
        Ok(1 << number)
    } else {
        Err(EmuError::InvalidArgument(format!("irq {number:#x}: numbers are 0 to 127")))
    }
}

impl Machine {
    /// Puts the controller's status registers on the register file (once).
    pub fn enable_irq_controller(&mut self) {
        if self.irq.is_none() {
            let cell = IrqCell::default();
            self.regs.borrow_mut().add_port(Box::new(port::StatusPort(Rc::clone(&cell))));
            self.irq = Some(cell);
        }
    }

    /// Whether [`Machine::enable_irq_controller`] has been called.
    #[must_use]
    pub fn irq_controller_enabled(&self) -> bool {
        self.irq.is_some()
    }

    /// Whether the firmware's mask register holds source `number` masked (also when it was never written).
    #[must_use]
    pub fn irq_masked(&self, number: u32) -> bool {
        let Some(reg) = MASK.get((number / 32) as usize) else { return true };
        let address = RIU + 2 * reg + 4 * (number % 32 / 16);
        let regs = self.regs.borrow();
        let latch = regs.latch();
        !latch.contains(address) || latch.latched(address, 2) & (1 << (number % 16)) != 0
    }

    /// Whether source `number` is pending.
    #[must_use]
    pub fn irq_pending(&self, number: u32) -> bool {
        let pending = self.irq.as_ref().map_or(0, |c| c.borrow().pending);
        bit(number).is_ok_and(|b| pending & b != 0)
    }

    /// Source `number` asks for service: it stays pending until [`Machine::lower_irq`] or, for numbers below 64, the
    /// firmware's acknowledge. Delivered now if the firmware can take it, otherwise at a later tick boundary.
    ///
    /// # Errors
    /// `InvalidArgument` for a number above 127; any error of the firmware's handler.
    pub fn raise_irq(&mut self, number: u32) -> EmuResult<()> {
        let b = bit(number)?;
        self.enable_irq_controller();
        if let Some(c) = &self.irq {
            c.borrow_mut().pending |= b;
        }
        self.deliver_irqs()
    }

    /// The source stops asking.
    ///
    /// # Errors
    /// `InvalidArgument` for a number above 127.
    pub fn lower_irq(&mut self, number: u32) -> EmuResult<()> {
        let b = bit(number)?;
        if let Some(c) = &self.irq {
            let mut c = c.borrow_mut();
            c.pending &= !b;
            c.shown &= !b;
        }
        Ok(())
    }

    pub(crate) fn irq_reset(&mut self) {
        // The stubbed R2 owes nothing once the pending bits are gone.
        self.stub_r2_reset();
        if let Some(c) = &self.irq {
            *c.borrow_mut() = IrqState::default();
        }
    }

    /// Runs the firmware's first-level dispatcher once for each line (FIQ, then IRQ) that has a pending unmasked
    /// source. Does nothing while the controller is off or interrupts are not enabled.
    ///
    /// # Errors
    /// Any error of the firmware's handler.
    pub(crate) fn deliver_irqs(&mut self) -> EmuResult<()> {
        let Some(cell) = self.irq.clone() else { return Ok(()) };
        for (line, group) in LINES {
            let pending = cell.borrow().pending & group;
            if pending == 0 || !self.irq_line_open(line) {
                continue;
            }
            let shown = (0..IRQ_SOURCES)
                .filter(|n| pending >> n & 1 != 0 && !self.irq_masked(*n))
                .fold(0u128, |acc, n| acc | 1 << n);
            if shown != 0 {
                cell.borrow_mut().shown = shown;
                let result = self.raise_interrupt(line);
                cell.borrow_mut().shown = 0;
                result?;
            }
        }
        Ok(())
    }

    fn irq_line_open(&self, line: u32) -> bool {
        let irq = self.board.interrupt;
        irq.handler.is_some() && self.cpu.sprs.get(SR) & irq.sr_mask != 0 && self.cpu.sprs.get(PICMR) & (1 << line) != 0
    }
}
