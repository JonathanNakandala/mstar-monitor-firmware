//! SPR access. `mfspr`/`mtspr` address SPR `ra + k` with r0 read as zero (the vendor simulator's rule, the Python
//! override); the `1` forms address a constant. An SPR outside the assumption table is `UnknownRegister`.

use super::Flow;
use crate::Cpu;
use crate::memory::CpuMemory;
use emu_aeon_decode::SprInsn;
use emu_core::{Addr, EmuResult, Reg, Width};

/// `r[ra] + k`, or just `k` when `ra` is r0 (the override: `((r[a] + k) & 0xffffffff) if a else k`).
fn number(cpu: &Cpu, ra: Reg, k: u16) -> u32 {
    if ra.index() == 0 { u32::from(k) } else { cpu.reg(ra).wrapping_add(u32::from(k)) }
}

/// Executes an `Spr` instruction.
pub(crate) fn exec(cpu: &mut Cpu, mem: &mut dyn CpuMemory, insn: &SprInsn) -> EmuResult<Flow> {
    match insn {
        SprInsn::Mfspr { rd, ra, spr } => {
            let v = cpu.read_spr(number(cpu, *ra, spr.0))?;
            cpu.set_reg(*rd, v);
        }
        SprInsn::Mtspr { ra, rb, spr } => {
            let n = number(cpu, *ra, spr.0);
            cpu.write_spr(n, cpu.reg(*rb))?;
        }
        SprInsn::Mfspr1 { rd, spr } => {
            let v = cpu.read_spr(u32::from(spr.0))?;
            cpu.set_reg(*rd, v);
        }
        // SLEIGH writes `*[register]n = rD` with a computed n; `translate.py` turns that into a STORE and ignores the
        // space, so PYTHON WRITES MEMORY AT ADDRESS n [C]. That is a Python bug; the Rust core writes SPR n.
        // `Quirks::mtspr1_stores_to_memory` reproduces the reference emulator: a 32-bit store at address n, no SPR write.
        SprInsn::Mtspr1 { rb, spr } if cpu.quirks.mtspr1_stores_to_memory => {
            mem.store(Addr::new(u32::from(spr.0)), Width::Word, cpu.reg(*rb))?;
        }
        SprInsn::Mtspr1 { rb, spr } => cpu.write_spr(u32::from(spr.0), cpu.reg(*rb))?,
    }
    Ok(Flow::Next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_bus::Bus;
    use emu_core::{EmuError, Spr};

    fn r(n: u8) -> Reg {
        Reg::new(n).unwrap()
    }

    #[test]
    fn the_spr_number_is_ra_plus_k_and_r0_reads_as_zero_there() {
        let mut c = Cpu::new();
        (c.r[0], c.r[5], c.r[6]) = (0x4000_0000, 0x2800, 0xabcd);
        exec(&mut c, &mut Bus::new(), &SprInsn::Mtspr { ra: r(5), rb: r(6), spr: Spr(1) }).unwrap();
        assert_eq!(c.sprs.get(0x2801), 0xabcd);
        exec(&mut c, &mut Bus::new(), &SprInsn::Mfspr { rd: r(7), ra: r(5), spr: Spr(1) }).unwrap();
        assert_eq!(c.r[7], 0xabcd);
        exec(&mut c, &mut Bus::new(), &SprInsn::Mtspr { ra: r(0), rb: r(6), spr: Spr(0x11) }).unwrap();
        assert_eq!(c.sr(), 0xabcd, "r0 holds 0x40000000 but is read as zero");
        assert_eq!(c.sprs.get(0x11), 0xa9cd, "the latch keeps SR bits 9 and 10 clear, they live in F and CY");
        assert_eq!(c.sprs.write_counts().get(&0x11), Some(&1));
    }

    #[test]
    fn spr_one_forms_use_the_constant_and_unknown_sprs_stop_the_run() {
        let mut c = Cpu::new();
        c.r[6] = 9;
        exec(&mut c, &mut Bus::new(), &SprInsn::Mtspr1 { rb: r(6), spr: Spr(0x2000) }).unwrap();
        exec(&mut c, &mut Bus::new(), &SprInsn::Mfspr1 { rd: r(7), spr: Spr(0x2000) }).unwrap();
        assert_eq!(c.r[7], 9);
        let unknown = exec(&mut c, &mut Bus::new(), &SprInsn::Mfspr1 { rd: r(7), spr: Spr(0x1234) });
        assert!(matches!(unknown, Err(EmuError::UnknownRegister(a)) if a.get() == 0x1234));
        assert!(exec(&mut c, &mut Bus::new(), &SprInsn::Mfspr { rd: r(7), ra: r(0), spr: Spr(0x1111) }).is_err());
    }
}
