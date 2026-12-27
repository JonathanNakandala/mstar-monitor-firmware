//! SR with bits 9 and 10 mirroring the flags F and CY, as the vendor simulator does.
//!
//! The stored SR latch keeps bits 9 and 10 clear; every read of SR (`mfspr`, the copy saved in ESR at an exception)
//! takes them from F and CY, and every write of SR (`mtspr`, `rfe`) sets F and CY from them. The OV flag is not
//! mirrored. With the `sr_flag_mirror` quirk off SR is a plain latch (the reference emulator's reading).

use crate::Cpu;
use crate::flags;
use crate::spr::{SR, SR_CY, SR_F};
use emu_core::{EmuResult, Spr};

const MIRROR: u32 = SR_F | SR_CY;

impl Cpu {
    /// SR as software reads it: the latch with bit 9 = F and bit 10 = CY.
    #[must_use]
    pub fn sr(&self) -> u32 {
        if !self.quirks.sr_flag_mirror {
            return self.sprs.get(SR);
        }
        let flag = |i: usize, bit: u32| if self.f.get(i).copied().unwrap_or(0) != 0 { bit } else { 0 };
        (self.sprs.get(SR) & !MIRROR) | flag(flags::F, SR_F) | flag(flags::CY, SR_CY)
    }

    /// Stores SR without counting a write: the latch loses bits 9 and 10, F and CY take them.
    pub(crate) fn set_sr(&mut self, value: u32) {
        if !self.quirks.sr_flag_mirror {
            self.sprs.set(SR, value);
            return;
        }
        self.sprs.set(SR, value & !MIRROR);
        self.set_flag(flags::F, value & SR_F != 0);
        self.set_flag(flags::CY, value & SR_CY != 0);
    }

    /// `mfspr` of SPR `n`: SR reads through the mirror, the others are plain latches.
    pub(crate) fn read_spr(&self, n: u32) -> EmuResult<u32> {
        let v = self.sprs.read(n)?;
        Ok(if n == u32::from(SR) { self.sr() } else { v })
    }

    /// `mtspr` of SPR `n`: counted as a write; a write of SR also sets F and CY.
    pub(crate) fn write_spr(&mut self, n: u32, value: u32) -> EmuResult<()> {
        self.sprs.write(n, value)?;
        if n == u32::from(crate::tick::TTMR) {
            self.ttmr_written(value);
        }
        if n == u32::from(SR) && self.quirks.sr_flag_mirror {
            self.set_sr(value);
        }
        Ok(())
    }

    /// Typed `mfspr` for callers holding a [`Spr`] (see [`Cpu::spr`]).
    pub(crate) fn spr_value(&self, spr: Spr) -> EmuResult<u32> {
        self.read_spr(u32::from(spr.0))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sr_reads_f_and_cy_and_writes_set_them() {
        let mut c = Cpu::new();
        assert_eq!(c.sr(), 1);
        c.set_flag(flags::F, true);
        assert_eq!(c.sr(), 1 | SR_F);
        c.set_flag(flags::CY, true);
        assert_eq!(c.read_spr(0x11), Ok(1 | SR_F | SR_CY));
        c.write_spr(0x11, 0x8001).unwrap();
        assert_eq!((c.f[flags::F], c.f[flags::CY], c.sr()), (0, 0, 0x8001));
        c.write_spr(0x11, 0x8401).unwrap();
        assert_eq!((c.f[flags::F], c.f[flags::CY], c.sr(), c.sprs.get(SR)), (0, 1, 0x8401, 0x8001));
        assert_eq!(c.sprs.write_counts().get(&SR), Some(&2));
    }

    #[test]
    fn sr_is_a_plain_latch_with_the_mirror_off() {
        let mut c = Cpu::new();
        c.quirks.sr_flag_mirror = false;
        c.set_flag(flags::F, true);
        c.set_flag(flags::CY, true);
        assert_eq!(c.read_spr(0x11), Ok(1), "F and CY do not show in SR");
        c.write_spr(0x11, 0x8601).unwrap();
        assert_eq!((c.f[flags::F], c.f[flags::CY]), (1, 1), "a write of SR leaves F and CY alone");
        assert_eq!(c.sr(), 0x8601);
        c.set_sr(0x0001);
        assert_eq!((c.sr(), c.f[flags::F]), (1, 1));
    }
}
