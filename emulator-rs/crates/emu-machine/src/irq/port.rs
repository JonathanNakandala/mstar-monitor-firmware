//! The status registers 0x1958..0x1960 and 0x1978..0x1980 as a port of the register file: 16 bits every 4 bytes.

use super::IrqCell;
use emu_bus::MmioPort;
use emu_core::EmuResult;

const FIQ: u32 = 0xA020_32B0;
const IRQ: u32 = 0xA020_32F0;
const SPAN: u32 = 0x10;

pub(super) struct StatusPort(pub IrqCell);

/// First source number of the 16-bit register holding `addr`, and whether it is a FIQ register.
fn register(addr: u32) -> (u32, bool) {
    let fiq = addr < IRQ;
    let base = if fiq { (FIQ, 0) } else { (IRQ, 64) };
    (base.1 + (addr - base.0) / 4 * 16, fiq)
}

impl MmioPort for StatusPort {
    fn owns(&self, addr: u32) -> bool {
        (FIQ..FIQ + SPAN).contains(&addr) || (IRQ..IRQ + SPAN).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let (first, _) = register(addr);
        let half = (self.0.borrow().shown >> first) as u32 & 0xFFFF;
        let value = half >> (8 * (addr & 3));
        Ok(if size >= 4 { value } else { value & ((1 << (8 * size)) - 1) })
    }

    /// A FIQ status write clears the pending bits that are written as 1; an IRQ status write does nothing.
    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let (first, fiq) = register(addr);
        if fiq {
            let written = if size >= 4 { value } else { value & ((1 << (8 * size)) - 1) };
            let clear = u128::from((written << (8 * (addr & 3))) & 0xFFFF) << first;
            let mut state = self.0.borrow_mut();
            state.pending &= !clear;
            state.shown &= !clear;
        }
        Ok(())
    }
}
