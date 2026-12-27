//! whole blocks: [`Cpu::step_block`] runs what one `Cpu.step_block` of the Python core runs.
//!
//! Python translates a basic block (up to 64 instructions, split before a hooked address, ended after an unconditional
//! jump or `rfe`, and before an unused opcode form while illegal traps are on), compiles it, and runs it. Tick delivery
//! and the state hash depend on those boundaries, so the machine needs them reproduced exactly:
//!
//! * `icount` grows by the number of instructions up to and including the one that left the block (a taken branch), by
//!   the whole block when it falls through, by 1 for an alignment trap (a Python quirk: earlier instructions of the block
//!   ran but are not counted) and by index + 1 for a bus error trap;
//! * `executed` gains every instruction of the block when it is TRANSLATED, whether or not it runs [C]; with the block
//!   cache that is once per translation. So it is not a coverage record: the coverage sink gets only the
//!   instructions that ran (up to the one that left the block);
//! * an instruction without semantics anywhere in the block stops the run before any of the block executes (Python
//!   fails in `compile_block`); an error mid-block leaves `pc` and `icount` where they were, registers and stores done.

use crate::Cpu;
use crate::cache::{BlockCache, CachedBlock};
use crate::classify::{ends_block, is_unused_form};
use crate::cpu::ExecutedKey;
use crate::groups::{self, Flow};
use crate::memory::CpuMemory;
use crate::semantics::has_semantics;
use crate::step::{Decoded, execute, fetch};
use emu_core::EmuResult;

/// Instructions per block at most.
pub const BLOCK_LIMIT: usize = 64;

fn executed_key(d: &Decoded) -> ExecutedKey {
    let len = d.len.min(4);
    let raw = if len < 4 { d.raw & !(u32::MAX >> (8 * len)) } else { d.raw };
    (d.pc, raw, len as u8)
}

impl Cpu {
    /// Decodes the block that starts at `pc`. Returns `None` for a block that is a single illegal-instruction trap.
    fn translate(&mut self, mem: &mut dyn CpuMemory) -> EmuResult<Option<Vec<Decoded>>> {
        let mut block: Vec<Decoded> = Vec::new();
        let mut at = self.pc;
        while block.len() < BLOCK_LIMIT {
            if !block.is_empty() && self.hook_filter.maybe(at) && self.hooks.contains_key(&at) {
                break;
            }
            let d = fetch(mem, at)?;
            if self.traps.illegal && is_unused_form(&d.insn) {
                if block.is_empty() {
                    self.pc = self.illegal(&d);
                    self.icount += 1;
                    return Ok(None);
                }
                break;
            }
            at = at.wrapping_add(d.len);
            let ends = ends_block(&d.insn);
            block.push(d);
            if ends {
                break;
            }
        }
        Ok(Some(block))
    }

    fn note_executed(&mut self, block: &[Decoded]) {
        if !self.track_executed {
            return;
        }
        self.executed.extend(block.iter().map(executed_key));
    }

    /// Gives the coverage sink instructions that have run.
    fn note_ran(&self, ran: &[Decoded]) {
        if self.track_executed {
            crate::sink::note(&self.exec_tag, ran.iter().map(executed_key));
        }
    }

    /// Runs one whole block at `pc` (see the module docs). A block is translated once and kept in the block
    /// cache (see [`crate::cache`]); it is re-translated when its bytes changed, the hook set changed or a trap switch
    /// changed, as the Python `Cpu.step_block` revalidation does.
    ///
    /// # Errors
    /// `UnknownInstruction` for any instruction of the block without semantics, `BadAccess` and friends when the
    /// matching trap switch is off, `UnknownRegister`, `Stuck` ...
    pub fn step_block(&mut self, mem: &mut dyn CpuMemory) -> EmuResult<()> {
        if let Some(handler) = self.deliver_tick(self.pc) {
            self.pc = handler;
            return Ok(());
        }
        self.cache.ensure();
        let start = self.pc;
        let slot = BlockCache::slot(start);
        let shape = self.shape();
        let generation = self.cache.generation;
        let mut buf = [0u8; BLOCK_LIMIT * 4];
        let hit = self.cache.entries.get(slot).and_then(Option::as_ref).is_some_and(|b| {
            b.start == start && b.generation == generation && b.shape == shape && b.matches(mem, &mut buf)
        });
        if !hit {
            let Some(insns) = self.translate(mem)? else { return Ok(()) };
            self.note_executed(&insns);
            if let Some(d) = insns.iter().find(|d| !has_semantics(&d.insn, self.quirks.ext_insn)) {
                return Err(groups::unknown(d.pc, d.raw));
            }
            let entry = CachedBlock::new(start, generation, shape, insns, mem);
            if let Some(place) = self.cache.entries.get_mut(slot) {
                *place = entry;
            }
        }
        // Take the instructions out of the slot while they run (they borrow nothing of `self`), then put them back.
        let Some(mut block) = self.cache.entries.get_mut(slot).and_then(Option::take) else {
            // The block could not be cached: run its first instruction alone.
            let first = fetch(mem, start)?;
            self.step(mem)?;
            self.note_ran(std::slice::from_ref(&first));
            return Ok(());
        };
        let mut ran = 0;
        let result = self.run_block(mem, &block.insns, block.end, &mut ran);
        if ran > block.noted {
            self.note_ran(block.insns.get(block.noted..ran).unwrap_or_default());
            block.noted = ran;
        }
        if block.generation == self.cache.generation
            && let Some(place) = self.cache.entries.get_mut(slot)
        {
            *place = Some(block);
        }
        result
    }

    /// `ran` gets the number of instructions of `block` that were reached.
    fn run_block(&mut self, mem: &mut dyn CpuMemory, block: &[Decoded], end: u32, ran: &mut usize) -> EmuResult<()> {
        let probe = mem.probes_insns();
        for (index, d) in block.iter().enumerate() {
            *ran = index + 1;
            let flow = execute(self, mem, d);
            if probe && flow.is_ok() {
                mem.insn_done(&d.insn, d.pc, &self.r);
            }
            match flow {
                Ok(Flow::Next) => {
                    // a pending tick is taken before the next instruction, so right after `ei` or an SR write
                    let next = d.pc.wrapping_add(d.len);
                    if let Some(handler) = self.deliver_tick(next) {
                        self.pc = handler;
                        self.icount += index as u64 + 1;
                        return Ok(());
                    }
                    if mem.stop_after_insn() {
                        self.pc = next;
                        self.icount += index as u64 + 1;
                        return Ok(());
                    }
                }
                Ok(Flow::Jump(target)) => {
                    self.pc = target;
                    self.icount += index as u64 + 1;
                    return Ok(());
                }
                Err(e) => {
                    let Some((handler, alignment)) = self.fault(&e, d.pc) else { return Err(e) };
                    self.pc = handler;
                    self.icount += if alignment { 1 } else { index as u64 + 1 };
                    return Ok(());
                }
            }
        }
        self.pc = end;
        self.icount += block.len() as u64;
        Ok(())
    }
}
