//! The few 8051 instructions of the stub at flash 0x0..0x87.
//!
//! The stub writes SFRs and external registers and then jumps to itself with interrupts off. Its effects are only
//! recorded: nothing in the AEON model depends on them.

use emu_core::{Addr, EmuError, EmuResult};
use std::collections::BTreeMap;

/// What the stub did.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Stub8051 {
    /// Instructions run until it parked.
    pub steps: u64,
    /// Where it parked (`sjmp self`).
    pub parked_at: u32,
    /// `(address, value)` XDATA writes in order.
    pub xdata_writes: Vec<(u16, u8)>,
    /// `(address, value)` direct-address writes in order.
    pub direct_writes: Vec<(u8, u8)>,
}

/// Runs the stub in `flash` for at most `limit` instructions.
///
/// # Errors
/// `UnknownInstruction` for an opcode the stub does not use, or when it does not park.
pub fn run(flash: &[u8], limit: u64) -> EmuResult<Stub8051> {
    let at = |i: u32| flash.get(i as usize).copied().unwrap_or(0);
    let (mut pc, mut acc, mut dptr) = (0u32, 0u8, 0u16);
    let mut xdata: BTreeMap<u16, u8> = BTreeMap::new();
    let (mut writes, mut direct) = (Vec::new(), Vec::new());
    for steps in 1..limit {
        let (op, a, b) = (at(pc), at(pc + 1), at(pc + 2));
        if op == 0x80 && a == 0xFE {
            return Ok(Stub8051 { steps, parked_at: pc, xdata_writes: writes, direct_writes: direct });
        }
        match op {
            0xC2 => {
                direct.push((a, 0));
                pc += 2;
            }
            0xE4 => (acc, pc) = (0, pc + 1),
            0xF5 => {
                direct.push((a, acc));
                pc += 2;
            }
            0x75 => {
                direct.push((a, b));
                pc += 3;
            }
            0x90 => (dptr, pc) = (u16::from(a) << 8 | u16::from(b), pc + 3),
            0x74 => (acc, pc) = (a, pc + 2),
            0x54 => (acc, pc) = (acc & a, pc + 2),
            0x44 => (acc, pc) = (acc | a, pc + 2),
            0xE0 => (acc, pc) = (xdata.get(&dptr).copied().unwrap_or(0), pc + 1),
            0xF0 => {
                xdata.insert(dptr, acc);
                writes.push((dptr, acc));
                pc += 1;
            }
            0xA3 => (dptr, pc) = (dptr.wrapping_add(1), pc + 1),
            _ => return Err(EmuError::UnknownInstruction { pc: Addr::new(pc), raw: u32::from(op) }),
        }
    }
    Err(EmuError::InvalidArgument("8051 stub did not park".into()))
}
