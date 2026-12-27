//! Fetch, decode, dispatch and the exception entry for one instruction.

use crate::Cpu;
use crate::classify::{is_unused_form, unused_len};
use crate::decode_cache;
use crate::groups::{self, Flow, alu, branch, cache, cmp, mem, spr, sys};
use crate::memory::CpuMemory;
use crate::semantics::has_semantics;
use crate::traps::{ALIGNMENT, BUS_ERROR, ILLEGAL, take};
use emu_aeon_decode::{Insn, decode};
use emu_core::{Addr, EmuError, EmuResult};
use std::rc::Rc;

/// A fetched and decoded instruction.
pub(crate) struct Decoded {
    pub(crate) pc: u32,
    pub(crate) insn: Insn,
    pub(crate) len: u32,
    /// The instruction's first four bytes as a big-endian word (missing bytes zero).
    pub(crate) raw: u32,
}

/// Reads the instruction window at `pc`: 4 bytes, or fewer next to the end of memory. Returns the buffer and the count.
fn read_window(mem: &mut dyn CpuMemory, pc: u32) -> EmuResult<([u8; 4], usize)> {
    let mut buf = [0u8; 4];
    let mut got = 0;
    let mut first_error = None;
    for n in [4usize, 3, 2, 1] {
        match buf.get_mut(..n).map(|w| mem.fetch(Addr::new(pc), w)) {
            Some(Ok(())) => {
                got = n;
                break;
            }
            Some(Err(e)) => {
                first_error.get_or_insert(e);
            }
            None => {}
        }
    }
    if got == 0 {
        return Err(first_error.unwrap_or(EmuError::BadAccess { addr: Addr::new(pc), width: emu_core::Width::Byte }));
    }
    Ok((buf, got))
}

fn decode_window(pc: u32, buf: [u8; 4], got: usize) -> EmuResult<Decoded> {
    let window = buf.get(..got).unwrap_or(&[]);
    let (insn, len) = decode(Addr::new(pc), window)?;
    let raw = buf.iter().fold(0u32, |acc, b| acc << 8 | u32::from(*b));
    Ok(Decoded { pc, insn, len: len as u32, raw })
}

/// Reads and decodes the instruction at `pc`. A window of 4 bytes is read, or fewer next to the end of memory.
pub(crate) fn fetch(mem: &mut dyn CpuMemory, pc: u32) -> EmuResult<Decoded> {
    let (buf, got) = read_window(mem, pc)?;
    decode_window(pc, buf, got)
}

/// [`fetch`] for the single-step path: the bytes are always read again (so a code write, a bank switch or a reloaded
/// module is seen at once), the decode is memoised on `(pc, the four bytes)` in [`crate::decode_cache`].
pub(crate) fn fetch_cached(mem: &mut dyn CpuMemory, pc: u32) -> EmuResult<Rc<Decoded>> {
    let (buf, got) = read_window(mem, pc)?;
    if got < 4 {
        return decode_window(pc, buf, got).map(Rc::new);
    }
    let raw = u32::from_be_bytes(buf);
    if let Some(hit) = decode_cache::lookup(pc, raw) {
        return Ok(hit);
    }
    let d = Rc::new(decode_window(pc, buf, got)?);
    decode_cache::store(&d);
    Ok(d)
}

/// Dispatches one decoded instruction. Does not touch `pc`, `icount` or the exception state.
pub(crate) fn execute(cpu: &mut Cpu, mem: &mut dyn CpuMemory, d: &Decoded) -> EmuResult<Flow> {
    let (pc, raw) = (d.pc, d.raw);
    if cpu.quirks.ext_insn && groups::ext_vendor::handles(&d.insn) {
        return groups::ext_vendor::exec(cpu, mem, &d.insn, pc, d.len);
    }
    let result = match &d.insn {
        Insn::Alu(i) => alu::exec(cpu, i, pc, d.len),
        Insn::Cmp(i) => Ok(cmp::exec(cpu, i)),
        Insn::Mem(i) => mem::exec(cpu, mem, i, pc),
        Insn::Branch(i) => Ok(branch::exec(cpu, i, pc, d.len, raw)),
        Insn::Spr(i) => spr::exec(cpu, mem, i),
        Insn::Sys(i) => sys::exec(cpu, i, pc),
        Insn::Cache(i) => Ok(cache::exec(i)),
        _ => Err(groups::unknown(pc, raw)),
    };
    // The group files do not know the raw bytes: fill them in.
    result.map_err(|e| match e {
        EmuError::UnknownInstruction { pc, raw: 0 } => groups::unknown(pc.get(), raw),
        other => other,
    })
}

impl Cpu {
    /// Enters an exception for the instruction at `pc` and returns the handler's address.
    pub(crate) fn enter(&mut self, vector: u32, pc: u32, size: u32, eear: Option<u32>) -> u32 {
        let mirror = self.sr();
        let (at, saved) = take(&mut self.sprs, self.traps, vector, pc, size, eear, mirror);
        self.exceptions.push((vector, saved));
        at
    }

    /// The exception an error becomes under the trap switches, as the handler's address, if any.
    ///
    /// A misaligned access raises vector 6 with EEAR the address; an access to no memory or a store to flash raises
    /// vector 2 with EEAR the faulting address, as the vendor simulator saves it (the reference emulator saved 0).
    pub(crate) fn fault(&mut self, e: &EmuError, pc: u32) -> Option<(u32, bool)> {
        match e {
            EmuError::Misaligned { addr, .. } if self.traps.alignment => {
                Some((self.enter(ALIGNMENT, pc, 0, Some(addr.get())), true))
            }
            EmuError::BadAccess { addr, .. } | EmuError::ReadOnlyStore(addr) if self.traps.bus_error => {
                Some((self.enter(BUS_ERROR, pc, 0, Some(addr.get())), false))
            }
            _ => None,
        }
    }

    /// The illegal-instruction exception for an unused form at `d.pc`; returns the handler's address.
    pub(crate) fn illegal(&mut self, d: &Decoded) -> u32 {
        self.enter(ILLEGAL, d.pc, unused_len(d.raw), None)
    }

    /// Executes exactly one instruction at `pc`: no hooks, no events, no block bookkeeping.
    ///
    /// `pc` and `icount` advance only if it completes. With the trap switches on, an unused opcode, a misaligned access
    /// or an access to no memory enters the exception instead (then `pc` is the vector address and `icount` still
    /// counts the instruction, as the Python block does). An unmodelled instruction is `UnknownInstruction`.
    ///
    /// # Errors
    /// Whatever stops the run: `UnknownInstruction`, `UnknownRegister`, `BadAccess`, `Stuck` ...
    pub fn step(&mut self, mem: &mut dyn CpuMemory) -> EmuResult<()> {
        if let Some(handler) = self.deliver_tick(self.pc) {
            self.pc = handler;
            return Ok(());
        }
        let d = fetch_cached(mem, self.pc)?;
        if self.traps.illegal && is_unused_form(&d.insn) {
            self.pc = self.illegal(&d);
            self.icount += 1;
            return Ok(());
        }
        if !has_semantics(&d.insn, self.quirks.ext_insn) {
            return Err(groups::unknown(d.pc, d.raw));
        }
        match execute(self, mem, &d) {
            Ok(flow) => {
                if mem.probes_insns() {
                    mem.insn_done(&d.insn, d.pc, &self.r);
                }
                self.pc = match flow {
                    Flow::Next => d.pc.wrapping_add(d.len),
                    Flow::Jump(t) => t,
                };
                self.icount += 1;
                Ok(())
            }
            Err(e) => match self.fault(&e, d.pc) {
                Some((handler, _)) => {
                    self.pc = handler;
                    self.icount += 1;
                    Ok(())
                }
                None => Err(e),
            },
        }
    }
}
