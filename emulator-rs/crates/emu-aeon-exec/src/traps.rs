//! Exceptions: the switches and the entry sequence of the Python core (`Cpu.take`).
//!
//! All switches are off by default: the stock boot and the decoder tests want to stop at the first
//! instruction or access the model does not know. Switch them on to run code that handles its own traps.
//! Which PC the chip saves is NOT known [U]: the vendor simulator saves the
//! faulting instruction (`epcr_after` false).

use crate::spr::{EEAR, EPCR, ESR, SR, SR_CY, SR_F, SprFile};

/// Vector for a bus error (an access to no memory).
pub const BUS_ERROR: u32 = 2;
/// Vector for a divide by zero: the same slot as the bus error, as the vendor simulator takes it [I: vendor simulator,
/// silicon unconfirmed]. A handler cannot tell the two apart by the vector alone.
pub const DIV_ZERO: u32 = 2;
/// Vector for the tick timer interrupt [I].
pub const TICK: u32 = 5;
/// Vector for a halfword or word access at an odd address.
pub const ALIGNMENT: u32 = 6;
/// Vector for an unused opcode form.
pub const ILLEGAL: u32 = 7;
/// Address of vector 0.
pub const VECTOR_BASE: u32 = 0x20_0000;
/// Distance between vectors.
pub const VECTOR_STRIDE: u32 = 0x100;
/// SR bits cleared on entry: TEE and IEE (the supervisor bit stays).
pub const SR_EXCEPTION_CLEARS: u32 = 0x6;

/// Which conditions raise an exception instead of stopping the run.
#[allow(clippy::struct_excessive_bools)] // five independent switches (four as in the Python core)
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct TrapConfig {
    /// An unused opcode form raises vector 7.
    pub illegal: bool,
    /// A halfword or word access at an odd address raises vector 6.
    pub alignment: bool,
    /// An access to no memory raises vector 2 (EPCR is the faulting instruction).
    pub bus_error: bool,
    /// A divide with a zero divisor (`bn.div`, `bn.divu`, `bg.divl`, `bg.divlr` with `ext_insn`) raises vector 2 with EPCR
    /// the divide and the destination register, F and CY untouched, instead of stopping the run with `Stuck` [I: vendor
    /// simulator, silicon unconfirmed]. EEAR is the address of the divide ([I]: the simulator saves EEAR equal to EPCR; earlier work had read the absolute value as non-address).
    pub div_zero: bool,
    /// Save the address of the instruction after the faulting one instead of the faulting one.
    pub epcr_after: bool,
}

/// Enters exception `vector` for the instruction at `pc` of `size` bytes; returns the handler's address.
///
/// EPCR, ESR and (for faults) EEAR are set and SR loses TEE and IEE. How the chip gets from the exception to the
/// stub at `0x200000 + 0x100 * vector` is not modelled beyond this [C: `cpu.py`]. The saved PC is also returned so the
/// caller can log it.
pub(crate) fn take(
    sprs: &mut SprFile,
    cfg: TrapConfig,
    vector: u32,
    pc: u32,
    size: u32,
    eear: Option<u32>,
    mirror: u32,
) -> (u32, u32) {
    let saved = if cfg.epcr_after { pc.wrapping_add(size) } else { pc };
    sprs.set(EPCR, saved);
    // ESR is the SR software would have read: the latch plus F and CY in bits 9 and 10 (`mirror`).
    sprs.set(ESR, sprs.get(SR) | (mirror & (SR_F | SR_CY)));
    if let Some(e) = eear {
        sprs.set(EEAR, e);
    }
    sprs.set(SR, (sprs.get(SR) | 1) & !SR_EXCEPTION_CLEARS);
    (VECTOR_BASE + VECTOR_STRIDE * vector, saved)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entry_sets_the_registers_and_the_vector() {
        let mut s = SprFile::default();
        s.set(SR, 0x8007);
        let (at, saved) = take(&mut s, TrapConfig::default(), ILLEGAL, 0x30_0004, 3, None, 0);
        assert_eq!((at, saved), (0x20_0700, 0x30_0004));
        assert_eq!((s.get(EPCR), s.get(ESR), s.get(SR) & 6), (0x30_0004, 0x8007, 0));
        let (at, _) = take(&mut s, TrapConfig::default(), ALIGNMENT, 0x30_0008, 0, Some(0x1235), 0);
        assert_eq!((at, s.get(EEAR)), (0x20_0600, 0x1235));
    }

    #[test]
    fn which_pc_is_saved_is_a_switch() {
        let mut s = SprFile::default();
        let cfg = TrapConfig { epcr_after: true, ..TrapConfig::default() };
        take(&mut s, cfg, ILLEGAL, 0x30_0004, 3, None, 0);
        assert_eq!(s.get(EPCR), 0x30_0007);
    }
}
