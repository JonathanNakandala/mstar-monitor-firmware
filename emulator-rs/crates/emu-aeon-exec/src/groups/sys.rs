//! `nop`, `rfe`, `ei` and `di`. Everything else in the group (`trap`, `sys`, `wait`, the syncs, `return`, `dm`, `em`)
//! has empty SLEIGH p-code and is not in the Python no-effect list, so Python stops on it [C]. `ei` and `di` are
//! modelled from the vendor simulator (grade [I]): `ei` sets SR bits 1 and 2 (TEE and IEE), `di` clears
//! them, nothing else changes (F and CY included), there is no delay slot, and the bits 9..5 of the encoding do not
//! matter. A pending tick (`crate::tick`) is taken right after `ei`, as after any instruction with SR[TEE] set; the
//! check is in the block and step loops, not here.

use super::{Flow, unknown};
use crate::Cpu;
use crate::spr::{EPCR, ESR, SR};
use crate::traps::SR_EXCEPTION_CLEARS;
use emu_aeon_decode::{SysInsn, SysOp};
use emu_core::EmuResult;

/// Executes a `Sys` instruction.
pub(crate) fn exec(cpu: &mut Cpu, insn: &SysInsn, pc: u32) -> EmuResult<Flow> {
    match insn {
        SysInsn::Nop { .. } => Ok(Flow::Next),
        // PC from EPCR, SR from ESR: the stock return path writes both [C: `translate.py` override].
        SysInsn::Op(SysOp::Rfe) => {
            let esr = cpu.sprs.get(ESR);
            cpu.set_sr(esr);
            Ok(Flow::Jump(cpu.sprs.get(EPCR)))
        }
        // the latch only: F and CY mirror bits are not touched [I: vendor simulator]
        SysInsn::Op(SysOp::Ei) => {
            cpu.sprs.set(SR, cpu.sprs.get(SR) | SR_EXCEPTION_CLEARS);
            Ok(Flow::Next)
        }
        SysInsn::Op(SysOp::Di) => {
            cpu.sprs.set(SR, cpu.sprs.get(SR) & !SR_EXCEPTION_CLEARS);
            Ok(Flow::Next)
        }
        _ => Err(unknown(pc, 0)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_aeon_decode::Enc;

    #[test]
    fn ei_sets_and_di_clears_tee_and_iee_and_touch_nothing_else() {
        let mut c = Cpu::new();
        c.set_sr(0x8601);
        assert_eq!(exec(&mut c, &SysInsn::Op(SysOp::Ei), 0).unwrap(), Flow::Next);
        assert_eq!(c.sr(), 0x8607);
        assert_eq!(exec(&mut c, &SysInsn::Op(SysOp::Di), 0).unwrap(), Flow::Next);
        assert_eq!(c.sr(), 0x8601);
    }

    #[test]
    fn rfe_jumps_to_epcr_and_restores_sr_and_other_system_forms_stop() {
        let mut c = Cpu::new();
        c.sprs.set(EPCR, 0x4000);
        c.sprs.set(ESR, 0x8007);
        assert_eq!(exec(&mut c, &SysInsn::Op(SysOp::Rfe), 0).unwrap(), Flow::Jump(0x4000));
        assert_eq!(c.sr(), 0x8007);
        assert_eq!(exec(&mut c, &SysInsn::Nop { enc: Enc::Medium, code: 5 }, 0).unwrap(), Flow::Next);
        assert!(exec(&mut c, &SysInsn::Trap { code: 1 }, 0x44).is_err());
        assert!(exec(&mut c, &SysInsn::Op(SysOp::Wait), 0x44).is_err());
    }
}
