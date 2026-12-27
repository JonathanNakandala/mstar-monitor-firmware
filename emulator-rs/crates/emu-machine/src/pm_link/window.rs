//! The mailbox window both sides see: the application's register bank `0x1033`, indices `0x80..=0xFF` (byte addresses
//! of the register file), and the PM core's XDATA `0x3380..0x3400`. One array of bytes behind both views, so the
//! doorbell, ready byte, request triple and data are the same cells for the PM code and the AP transport ([C]:
//! the PM reaches `0x1033xx` through the accessors `0x311d`/`0x32bf` with `P2 = 0x10`, `DPH = 0x33`).
//!
//! The PM side ignores `P2`: every `MOVX` to `0x3380..0x3400` reaches the window. The GP27U and KTC PM code has no direct
//! access to `0x33xx` registers of its own (bank 0 has no `MOV DPTR,#33xx`) [C], so nothing else aliases it.

use emu_bus::{MmioPort, Region};
use emu_core::{EmuError, EmuResult, Width};
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// First PM XDATA address of the window.
pub(crate) const BASE: u16 = 0x3380;
/// Bytes in the window.
pub(crate) const LEN: usize = 0x80;
/// Window offset of the doorbell (register index `0xC0`).
pub(crate) const DOORBELL: usize = 0x40;
/// Byte address of register index 0 of bank `0x1033` (the application's 16-bit register numbering: `0xA000_0000 + 2 *
/// register`).
const BANK: u32 = 0xA000_0000 + 2 * 0x10_3300;

/// What the two views share.
pub(crate) struct Shared {
    pub(crate) bytes: RefCell<[u8; LEN]>,
    /// The application has rung the doorbell at least once.
    pub(crate) activated: Cell<bool>,
}

impl Shared {
    pub(crate) fn new() -> Rc<Self> {
        Rc::new(Self { bytes: RefCell::new([0; LEN]), activated: Cell::new(false) })
    }
}

/// The PM's XDATA view.
pub(crate) struct PmWindow(pub(crate) Rc<Shared>);

fn bad(offset: u32) -> EmuError {
    EmuError::BadAccess { addr: emu_core::Addr::new(u32::from(BASE) + offset), width: Width::Byte }
}

impl Region for PmWindow {
    fn size(&self) -> u32 {
        LEN as u32
    }

    fn read(&mut self, offset: u32, _width: Width) -> EmuResult<u32> {
        self.0.bytes.borrow().get(offset as usize).map(|b| u32::from(*b)).ok_or_else(|| bad(offset))
    }

    fn write(&mut self, offset: u32, _width: Width, value: u32) -> EmuResult<()> {
        let mut bytes = self.0.bytes.borrow_mut();
        *bytes.get_mut(offset as usize).ok_or_else(|| bad(offset))? = value as u8;
        Ok(())
    }

    fn read_block(&self, offset: u32, out: &mut [u8]) -> EmuResult<()> {
        let bytes = self.0.bytes.borrow();
        let src = bytes.get(offset as usize..).and_then(|s| s.get(..out.len())).ok_or_else(|| bad(offset))?;
        out.copy_from_slice(src);
        Ok(())
    }
}

/// The window offset of the application byte at `addr`, if it is one of the 128 window registers: index `i` of the bank
/// lives at `BANK + 2 i` for even `i` and `BANK + 2 i - 1` for odd `i` (a 16-bit register's low and high byte).
fn offset_of(addr: u32) -> Option<usize> {
    let o = addr.checked_sub(BANK)?;
    let index = match o % 4 {
        0 => o / 2,
        1 => o.div_ceil(2),
        _ => return None,
    };
    index.checked_sub(0x80).filter(|i| (*i as usize) < LEN).map(|i| i as usize)
}

/// The application's view: a port of the register file, served before the strict table and the rules.
pub(crate) struct ApPort(pub(crate) Rc<Shared>);

impl MmioPort for ApPort {
    fn owns(&self, addr: u32) -> bool {
        offset_of(addr).is_some()
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let bytes = self.0.bytes.borrow();
        let byte = |k: u32| offset_of(addr + k).and_then(|o| bytes.get(o)).copied().unwrap_or(0);
        Ok((0..size.min(4)).fold(0, |acc, k| acc | u32::from(byte(k)) << (8 * k)))
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let mut bytes = self.0.bytes.borrow_mut();
        for k in 0..size.min(4) {
            let Some(slot) = offset_of(addr + k).and_then(|o| bytes.get_mut(o)) else { continue };
            *slot = (value >> (8 * k)) as u8;
            if offset_of(addr + k) == Some(DOORBELL) && *slot != 0 {
                self.0.activated.set(true);
            }
        }
        Ok(())
    }
}
