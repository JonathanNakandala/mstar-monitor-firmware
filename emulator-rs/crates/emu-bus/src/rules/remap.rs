//! Writes that change the memory map: the DRAM remap and the flash window.

use super::{RegisterRule, RuleCtx};
use crate::MapControl;
use emu_core::{Addr, EmuError, EmuResult};

/// Remap control register: writing [`REMAP_VALUE`] makes low memory DRAM from then on.
pub const REMAP_CONTROL: u32 = 0xA020_1F00;
/// The only value accepted at [`REMAP_CONTROL`].
pub const REMAP_VALUE: u32 = 0x2F;
/// Flash window base register: [`WINDOW_VALUE`] turns the window at 0xc0000000 on, 0 turns it off.
pub const WINDOW_BASE: u32 = 0xA020_1F58;
/// The only non-zero value accepted at [`WINDOW_BASE`].
pub const WINDOW_VALUE: u32 = 0xC000;

/// Python `Bus.write` branches for the two registers above [C]. Any other value is `UnknownRegister` (raised after the
/// value was latched).
pub struct RemapRule {
    control: MapControl,
}

impl RemapRule {
    /// A rule driving `control`.
    #[must_use]
    pub fn new(control: MapControl) -> Self {
        Self { control }
    }
}

impl RegisterRule for RemapRule {
    fn name(&self) -> &'static str {
        "remap"
    }

    fn special(&self) -> Vec<u32> {
        vec![REMAP_CONTROL, WINDOW_BASE]
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        super::exact(self.special())
    }

    fn write(&mut self, addr: u32, _size: u32, value: u32, _cx: &RuleCtx<'_>) -> EmuResult<()> {
        match addr {
            REMAP_CONTROL if value != REMAP_VALUE => Err(EmuError::UnknownRegister(Addr::new(addr))),
            REMAP_CONTROL => {
                self.control.set_xip(false);
                Ok(())
            }
            WINDOW_BASE if value != 0 && value != WINDOW_VALUE => Err(EmuError::UnknownRegister(Addr::new(addr))),
            WINDOW_BASE => {
                self.control.set_window_on(value == WINDOW_VALUE);
                Ok(())
            }
            _ => Ok(()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::XcLatch;

    #[test]
    fn remap_and_window() {
        let ctl = MapControl::new();
        let mut r = RemapRule::new(ctl.clone());
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "" };
        assert!(r.write(REMAP_CONTROL, 1, 0x2e, &cx).is_err());
        assert!(ctl.xip());
        r.write(REMAP_CONTROL, 1, 0x2f, &cx).unwrap();
        assert!(!ctl.xip());
        r.write(WINDOW_BASE, 2, 0xc000, &cx).unwrap();
        assert!(ctl.window_on());
        r.write(WINDOW_BASE, 2, 0, &cx).unwrap();
        assert!(!ctl.window_on());
        assert!(r.write(WINDOW_BASE, 2, 5, &cx).is_err());
    }
}
