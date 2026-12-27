//! Loads and stores. Address `ra + off` wraps at 32 bits; data is little-endian; a halfword store writes the low 16
//! bits of the register, a byte store the low 8 [C: SLEIGH `rD[16,16]`/`rD[24,8]` numbered from the top].
//! With `TrapConfig::alignment` on, a halfword or word access at an unaligned address fails with `Misaligned` before
//! touching memory (the dispatcher turns it into vector 6); otherwise unaligned accesses go to memory as they are.

use super::{Flow, unknown};
use crate::Cpu;
use crate::memory::CpuMemory;
use emu_aeon_decode::MemInsn;
use emu_core::{Addr, EmuError, EmuResult, Width};

fn address(cpu: &Cpu, pc: u32, base: u32, off: i32, width: Width, store: bool) -> EmuResult<Addr> {
    let a = Addr::new(base.wrapping_add(off as u32));
    if width.bytes() > 1 && !a.is_aligned(width) {
        let half = width == Width::Half;
        let kind = match (store, half) {
            (false, true) => "load2",
            (false, false) => "load4",
            (true, true) => "store2",
            (true, false) => "store4",
        };
        crate::sink::fault(&cpu.exec_tag, pc, kind, a.get());
        if cpu.traps.alignment {
            return Err(EmuError::Misaligned { addr: a, width });
        }
    }
    Ok(a)
}

fn extend(value: u32, width: Width, signed: bool) -> u32 {
    match (width, signed) {
        (Width::Byte, true) => i32::from(value as u8 as i8) as u32,
        (Width::Half, true) => i32::from(value as u16 as i16) as u32,
        _ => value,
    }
}

/// Executes a `Mem` instruction.
pub(crate) fn exec(cpu: &mut Cpu, mem: &mut dyn CpuMemory, insn: &MemInsn, pc: u32) -> EmuResult<Flow> {
    match insn {
        MemInsn::Load { width, signed, rd, ra, off, .. } => {
            let a = address(cpu, pc, cpu.reg(*ra), *off, *width, false)?;
            let v = mem.load(a, *width)?;
            cpu.set_reg(*rd, extend(v, *width, *signed));
        }
        MemInsn::Store { width, ra, off, rb, .. } => {
            let a = address(cpu, pc, cpu.reg(*ra), *off, *width, true)?;
            mem.store(a, *width, cpu.reg(*rb) & width.mask())?;
        }
        // The vendor's pc-relative load has no SLEIGH semantics, so Python stops on it [C]. Its destination is not
        // in the vendor syntax [U].
        MemInsn::Pclwz { .. } => return Err(unknown(pc, 0)),
    }
    Ok(Flow::Next)
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_aeon_decode::Enc;
    use emu_bus::{Bus, Ram};
    use emu_core::Reg;

    fn r(n: u8) -> Reg {
        Reg::new(n).unwrap()
    }

    fn bus() -> Bus {
        let mut b = Bus::new();
        b.add_mapped(Box::new(Ram::new(0x1000, 0x5a)), Addr::new(0x2000)).unwrap();
        b
    }

    fn load(width: Width, signed: bool, off: i32) -> MemInsn {
        MemInsn::Load { enc: Enc::Long, width, signed, rd: r(3), ra: r(4), off }
    }

    fn store(width: Width, off: i32) -> MemInsn {
        MemInsn::Store { enc: Enc::Long, width, ra: r(4), off, rb: r(5) }
    }

    #[test]
    fn stores_write_the_low_bytes_little_endian_and_loads_extend() {
        let (mut c, mut b) = (Cpu::new(), bus());
        (c.r[4], c.r[5]) = (0x2100, 0x1234_80f1);
        for (w, want) in [(Width::Byte, 0xf1), (Width::Half, 0x80f1), (Width::Word, 0x1234_80f1)] {
            exec(&mut c, &mut b, &store(w, -0x100 + 8), 0).unwrap();
            exec(&mut c, &mut b, &load(w, false, -0x100 + 8), 0).unwrap();
            assert_eq!(c.r[3], want);
        }
        exec(&mut c, &mut b, &load(Width::Byte, true, -0x100 + 8), 0).unwrap();
        assert_eq!(c.r[3], 0xffff_fff1, "the low byte 0xf1 of the last store, sign extended");
        exec(&mut c, &mut b, &store(Width::Half, 0), 0).unwrap();
        exec(&mut c, &mut b, &load(Width::Half, true, 0), 0).unwrap();
        assert_eq!(c.r[3], 0xffff_80f1);
        assert_eq!(b.read(Addr::new(0x2100), Width::Byte), Ok(0xf1));
        assert_eq!(b.read(Addr::new(0x2101), Width::Byte), Ok(0x80));
    }

    #[test]
    fn a_misaligned_access_is_refused_only_when_the_alignment_switch_is_on() {
        let (mut c, mut b) = (Cpu::new(), bus());
        c.r[4] = 0x2001;
        assert!(exec(&mut c, &mut b, &load(Width::Word, false, 0), 0).is_ok());
        assert!(exec(&mut c, &mut b, &load(Width::Byte, false, 0), 0).is_ok());
        c.traps.alignment = true;
        assert_eq!(
            exec(&mut c, &mut b, &load(Width::Half, false, 0), 0),
            Err(EmuError::Misaligned { addr: Addr::new(0x2001), width: Width::Half })
        );
        assert!(exec(&mut c, &mut b, &store(Width::Byte, 0), 0).is_ok(), "bytes are never misaligned");
    }

    #[test]
    fn an_access_to_nowhere_fails_without_changing_the_destination() {
        let (mut c, mut b) = (Cpu::new(), bus());
        (c.r[3], c.r[4]) = (77, 0x9000_0000);
        assert!(matches!(exec(&mut c, &mut b, &load(Width::Word, false, 0), 0), Err(EmuError::BadAccess { .. })));
        assert_eq!(c.r[3], 77);
    }
}
