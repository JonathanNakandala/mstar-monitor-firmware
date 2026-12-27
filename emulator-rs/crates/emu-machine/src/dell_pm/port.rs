//! The registers both processors of the Dell reach. They live in one 64 KiB array, which is also the 8051's XDATA
//! (the 8051 sees register `0x10xxxx` at `0xxxxx`: its core does not keep the P2 page apart [I]). The application sees
//! register `r` at `0xa0000000 + 2r - (r & 1)`, and reaches 8051 XDATA above 0x4000 through the bridge at 0x3c00.

use emu_bus::MmioPort;
use emu_core::EmuResult;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// What both sides share.
pub(crate) struct Shared {
    /// 8051 XDATA, registers included.
    pub(crate) x: RefCell<Vec<u8>>,
    /// The application's bridge registers 0x3c00..0x3c07.
    pub(crate) bridge: RefCell<[u8; 8]>,
    /// Times the application has fired the 8051 reset.
    pub(crate) resets: Cell<u32>,
    /// What register 0x10fc reads while the 8051 runs; `None` leaves the register to the machine (reads 0).
    pub(crate) status: Cell<Option<u8>>,
}

impl Shared {
    pub(crate) fn get(&self, at: u16) -> u8 {
        self.x.borrow().get(usize::from(at)).copied().unwrap_or(0)
    }

    pub(crate) fn set(&self, at: u16, value: u8) {
        if let Some(b) = self.x.borrow_mut().get_mut(usize::from(at)) {
            *b = value;
        }
    }
}

/// Whether register number `r` is shared.
fn shared_register(r: u32) -> bool {
    matches!(r, 0x38A | 0x398 | 0x399 | 0x39D | 0x424 | 0x42C | 0x42E | 0x10F4 | 0x10F6..=0x10F9)
        || matches!(r, 0x10_181A | 0x10_181E | 0x10_181F | 0x10_3380..=0x10_338F)
        || (0x3C00..=0x3C07).contains(&r)
}

/// The application's side.
pub(crate) struct ApPort(pub(crate) Rc<Shared>);

impl ApPort {
    /// The register number of an application address this port serves.
    fn register(&self, addr: u32) -> Option<u32> {
        let o = addr.checked_sub(0xA000_0000)?;
        let r = match o % 4 {
            0 => o / 2,
            1 => o.div_ceil(2),
            _ => return None,
        };
        (shared_register(r) || (self.0.status.get().is_some() && (0x10FC..=0x10FE).contains(&r))).then_some(r)
    }

    fn get(&self, r: u32) -> u8 {
        if let Some(b) = r.checked_sub(0x3C00).filter(|i| *i < 8) {
            return self.0.bridge.borrow().get(b as usize).copied().unwrap_or(0);
        }
        if (0x10FC..=0x10FE).contains(&r) {
            return if r == 0x10FC { self.0.status.get().unwrap_or(0) } else { 0 };
        }
        self.0.get(r as u16)
    }

    fn set(&self, r: u32, value: u8) {
        if let Some(i) = r.checked_sub(0x3C00).filter(|i| *i < 8) {
            let mut bridge = self.0.bridge.borrow_mut();
            let [data, result, low, high, _, _, control, _] = &mut *bridge;
            match i {
                0 => *data = value,
                1 => *result = value,
                2 => *low = value,
                3 => *high = value,
                6 => {
                    let at = 0x4000_u16.wrapping_add(u16::from_le_bytes([*low, *high]));
                    if value & 1 != 0 {
                        self.0.set(at, *data);
                    }
                    if value & 2 != 0 {
                        *result = self.0.get(at);
                    }
                    // The request bits and the busy bit read back clear.
                    *control = 0;
                }
                _ => {}
            }
            return;
        }
        let old = self.get(r);
        self.0.set(r as u16, value);
        let password = (self.0.get(0x398), self.0.get(0x399)) == (0x9F, 0x82);
        if r == 0x39D && password && old & 0x40 == 0 && value & 0x40 != 0 {
            self.0.resets.set(self.0.resets.get() + 1);
        }
    }
}

impl MmioPort for ApPort {
    fn owns(&self, addr: u32) -> bool {
        self.register(addr).is_some()
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        Ok((0..size.min(4))
            .fold(0, |a, k| a | u32::from(self.register(addr + k).map_or(0, |r| self.get(r))) << (8 * k)))
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        for k in 0..size.min(4) {
            if let Some(r) = self.register(addr + k) {
                self.set(r, (value >> (8 * k)) as u8);
            }
        }
        Ok(())
    }

    fn label(&self) -> &'static str {
        "Dell 8051 shared registers"
    }
}

#[cfg(test)]
mod tests {
    use super::{ApPort, Shared};
    use emu_bus::MmioPort;
    use std::cell::{Cell, RefCell};
    use std::rc::Rc;

    fn port() -> ApPort {
        ApPort(Rc::new(Shared {
            x: RefCell::new(vec![0; 0x1_0000]),
            bridge: RefCell::new([0; 8]),
            resets: Cell::new(0),
            status: Cell::new(None),
        }))
    }

    #[test]
    fn the_bridge_reads_and_writes_xdata_above_0x4000() {
        let mut p = port();
        // Address 0x1f80 (XDATA 0x5f80), value 0x21, write request.
        p.write(0xA000_7804, 2, 0x1F80).unwrap();
        p.write(0xA000_7800, 1, 0x21).unwrap();
        p.write(0xA000_780C, 1, 1).unwrap();
        assert_eq!(p.0.get(0x5F80), 0x21);
        p.0.set(0x5F80, 0x42);
        p.write(0xA000_780C, 1, 2).unwrap();
        assert_eq!(p.read(0xA000_7801, 1).unwrap(), 0x42);
    }

    #[test]
    fn the_reset_needs_the_password_and_a_rising_fire_bit() {
        let mut p = port();
        // Register 0x39d is at 0xa0000739, 0x398 at 0xa0000730.
        p.write(0xA000_0739, 1, 0x40).unwrap();
        assert_eq!(p.0.resets.get(), 0);
        p.write(0xA000_0739, 1, 0).unwrap();
        p.write(0xA000_0730, 2, 0x829F).unwrap();
        p.write(0xA000_0739, 1, 0x40).unwrap();
        p.write(0xA000_0739, 1, 0x40).unwrap();
        assert_eq!(p.0.resets.get(), 1);
    }
}
