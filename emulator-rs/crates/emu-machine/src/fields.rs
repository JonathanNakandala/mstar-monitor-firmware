//! The comparable state (`emu_core::StateFields`) with SHA-256 digests of the big memories, and a quick digest of the
//! whole field set. The Python `state_hash.py` hashes a `repr()` and cannot be reproduced; the shared contract is the
//! field set (see `emu_core::StateFields`), so the differential tests compare field by field.

use crate::machine::Machine;
use emu_bus::{LatchView, Ram};
use emu_core::{Addr, StateFields};
use sha2::{Digest, Sha256};

const SRAM: Addr = Addr::new(0xB000_0000);
const SRAM_SIZE: usize = 0x1_0000;

fn finish(hasher: Sha256) -> [u8; 32] {
    let mut out = [0u8; 32];
    out.copy_from_slice(&hasher.finalize());
    out
}

/// SHA-256 of the whole address space of `ram`, written pages as they are and the rest as the fill.
fn hash_ram(ram: &Ram) -> [u8; 32] {
    let blank = vec![ram.fill(); Ram::PAGE_SIZE];
    let mut hasher = Sha256::new();
    for index in 0..ram.page_count() {
        hasher.update(ram.page(index).unwrap_or(&blank));
    }
    finish(hasher)
}

impl Machine {
    /// Every field. Hashing the 256 MiB DRAM takes a moment; see [`Machine::state_fields_with`] to skip it.
    #[must_use]
    pub fn state_fields(&self) -> StateFields {
        self.state_fields_with(true, true)
    }

    /// The fields, with the DRAM and/or SRAM digests computed only if asked (a skipped digest is all zero).
    #[must_use]
    pub fn state_fields_with(&self, dram: bool, sram: bool) -> StateFields {
        let mut f = StateFields {
            r: self.cpu.r,
            f: self.cpu.f,
            pc: self.cpu.pc,
            icount: self.cpu.icount,
            sprs: self.cpu.sprs.sorted(),
            interrupts: self.shared.interrupts.get(),
            skipped_delays: self.shared.skipped.get(),
            executed_len: self.cpu.executed_len(),
            latch: self.regs.borrow().latch().iter().collect(),
            ..StateFields::default()
        };
        if dram {
            f.dram_sha256 = self.map.dram().with(|ram| hash_ram(ram));
        }
        if sram {
            let mut bytes = vec![0u8; SRAM_SIZE];
            if self.map.read_block(SRAM, &mut bytes).is_ok() {
                f.sram_sha256 = finish(Sha256::new().chain_update(&bytes));
            }
        }
        f
    }

    /// The XC sub-bank currently selected in the register file (the latched byte at 0xA0205E00).
    #[must_use]
    pub fn subbank(&self) -> u8 {
        self.regs.borrow().latch().subbank()
    }
}

/// A quick SHA-256 over every field (not Python's `repr()` digest; only equal states give equal digests on this side).
#[must_use]
pub fn digest(f: &StateFields) -> [u8; 32] {
    let mut h = Sha256::new();
    h.update(f.dram_sha256);
    h.update(f.sram_sha256);
    f.r.iter().for_each(|v| h.update(v.to_le_bytes()));
    h.update(f.f);
    h.update(f.pc.to_le_bytes());
    h.update(f.icount.to_le_bytes());
    for (n, v) in &f.sprs {
        h.update(n.to_le_bytes());
        h.update(v.to_le_bytes());
    }
    h.update(f.interrupts.to_le_bytes());
    h.update(f.skipped_delays.to_le_bytes());
    h.update(f.executed_len.to_le_bytes());
    for (k, b) in &f.latch {
        h.update(k.to_le_bytes());
        h.update([*b]);
    }
    finish(h)
}
