//! The core state and its accessors.

use crate::cache::BlockCache;
use crate::flags;
use crate::hooks::{EventFn, Hook, HookFilter};
use crate::quirks::Quirks;
use crate::spr::SprFile;
use crate::traps::TrapConfig;
use emu_bus::rules::AddrHasher;
use emu_core::{Addr, Reg, Spr};
use std::collections::{BTreeMap, HashSet};
use std::hash::BuildHasherDefault;

/// The start address after reset.
pub const RESET_PC: u32 = 0x100;

/// The key of the executed-instruction set: address and raw bytes.
pub(crate) type ExecutedKey = (u32, u32, u8);

/// The AEON core. Fields match the Python `Cpu` (`r`, `f`, `sprs`, `pc`, `icount`).
pub struct Cpu {
    /// General-purpose registers. r0 is an ordinary register in this model (as in the Python core): only the
    /// `mfspr`/`mtspr` address computation treats r0 as zero [C: `translate.py` override].
    pub r: [u32; Reg::COUNT],
    /// The flag bytes F, CY, OV (see [`crate::flags`]).
    pub f: [u8; 3],
    /// Program counter.
    pub pc: u32,
    /// Instructions executed.
    pub icount: u64,
    /// Special-purpose registers.
    pub sprs: SprFile,
    /// Which conditions raise exceptions (all off by default).
    pub traps: TrapConfig,
    /// Reference-versus-vendor switches (all off by default).
    pub quirks: Quirks,
    /// The icount at which [`Cpu::run_until`] calls the event callback at the top of the next loop pass.
    pub next_event: u64,
    /// Exceptions taken: `(vector, saved EPCR)`.
    pub exceptions: Vec<(u32, u32)>,
    /// A tick-timer interrupt is pending (see [`crate::tick`]); false unless something calls [`Cpu::raise_tick`].
    pub tick_pending: bool,
    pub(crate) hooks: BTreeMap<u32, Hook>,
    pub(crate) hook_filter: HookFilter,
    pub(crate) hook_touched: Option<(u32, bool)>,
    pub(crate) event: Option<EventFn>,
    pub(crate) event_touched: bool,
    pub(crate) executed: HashSet<ExecutedKey, BuildHasherDefault<AddrHasher>>,
    pub(crate) track_executed: bool,
    /// Names this core in the coverage sink (`EMU_EXEC_DIR`): the machine sets the board id.
    pub exec_tag: String,
    pub(crate) cache: BlockCache,
}

/// Everything about a [`Cpu`] that is plain data (hooks and the event callback are not part of it), for snapshots.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CpuState {
    /// Registers.
    pub r: [u32; Reg::COUNT],
    /// Flags.
    pub f: [u8; 3],
    /// Program counter.
    pub pc: u32,
    /// Instruction count.
    pub icount: u64,
    /// Event time.
    pub next_event: u64,
    /// SPR values.
    pub sprs: BTreeMap<u16, u32>,
    /// SPR write counts.
    pub spr_writes: BTreeMap<u16, u64>,
    /// The executed (address, bytes) set.
    pub executed: Vec<ExecutedKey>,
    /// A tick is pending (always false in machine snapshots: the machine delivers its tick itself).
    pub tick_pending: bool,
}

impl Cpu {
    /// A core at reset (`pc` 0x100 as in the Python `Machine.RESET`), SR 1.
    #[must_use]
    pub fn new() -> Self {
        Self {
            r: [0; Reg::COUNT],
            f: [0; 3],
            pc: RESET_PC,
            icount: 0,
            sprs: SprFile::default(),
            traps: TrapConfig::default(),
            quirks: Quirks::default(),
            next_event: 0,
            exceptions: Vec::new(),
            tick_pending: false,
            hooks: BTreeMap::new(),
            hook_filter: HookFilter::new(),
            hook_touched: None,
            event: None,
            event_touched: false,
            executed: HashSet::default(),
            track_executed: true,
            exec_tag: String::new(),
            cache: BlockCache::new(),
        }
    }

    /// `mfspr`: the value of SPR `spr` (0 if never written).
    ///
    /// # Errors
    /// `UnknownRegister` for an SPR outside the assumption table.
    pub fn spr(&self, spr: Spr) -> emu_core::EmuResult<u32> {
        self.spr_value(spr)
    }

    /// `mtspr`: writes SPR `spr` (the table check applies and the write is counted).
    ///
    /// # Errors
    /// `UnknownRegister` for an SPR outside the assumption table.
    pub fn set_spr(&mut self, spr: Spr, value: u32) -> emu_core::EmuResult<()> {
        self.write_spr(u32::from(spr.0), value)
    }

    /// The compare flag F.
    #[must_use]
    pub fn flag(&self) -> bool {
        self.f.get(flags::F).copied().unwrap_or(0) != 0
    }

    pub(crate) fn set_flag(&mut self, index: usize, value: bool) {
        if let Some(slot) = self.f.get_mut(index) {
            *slot = flags::bit(value);
        }
    }

    /// What the shape of a translated block depends on besides the bytes: the trap switches.
    pub(crate) fn shape(&self) -> u8 {
        u8::from(self.traps.illegal) | u8::from(self.traps.alignment) << 1 | u8::from(self.traps.bus_error) << 2
    }

    pub(crate) fn reg(&self, r: Reg) -> u32 {
        self.r.get(r.index()).copied().unwrap_or(0)
    }

    pub(crate) fn set_reg(&mut self, r: Reg, value: u32) {
        if let Some(slot) = self.r.get_mut(r.index()) {
            *slot = value;
        }
    }

    /// Number of distinct executed (address, bytes) pairs: `len(Cpu.executed)`. It is a translation-time count
    /// (see [`Cpu::step_block`]); single [`Cpu::step`] calls do not add to it.
    #[must_use]
    pub fn executed_len(&self) -> u64 {
        self.executed.len() as u64
    }

    /// Turns the executed-set bookkeeping of [`Cpu::step_block`] on or off (on by default; it costs time).
    pub fn track_executed(&mut self, on: bool) {
        self.track_executed = on;
    }

    /// For hooks standing in for a function: sets r3, clobbers the scratch registers and returns the address in r9.
    pub fn return_from(&mut self, value: u32) -> u32 {
        for n in (4..9).chain(23..32) {
            if let Some(slot) = self.r.get_mut(n) {
                *slot = 0x5A5A_0000 + n as u32;
            }
        }
        self.r[3] = value;
        self.r[9]
    }

    /// The program counter as an address.
    #[must_use]
    pub fn addr(&self) -> Addr {
        Addr::new(self.pc)
    }

    /// The plain-data state for snapshots.
    #[must_use]
    pub fn state(&self) -> CpuState {
        let mut executed: Vec<ExecutedKey> = self.executed.iter().copied().collect();
        executed.sort_unstable();
        CpuState {
            r: self.r,
            f: self.f,
            pc: self.pc,
            icount: self.icount,
            next_event: self.next_event,
            sprs: self.sprs.sorted().into_iter().collect(),
            spr_writes: self.sprs.write_counts().clone(),
            executed,
            tick_pending: self.tick_pending,
        }
    }

    /// Puts back a state from [`Cpu::state`]. Hooks, traps and the event callback are left alone.
    pub fn restore(&mut self, s: &CpuState) {
        self.r = s.r;
        self.f = s.f;
        self.pc = s.pc;
        self.icount = s.icount;
        self.next_event = s.next_event;
        self.sprs.restore(s.sprs.clone(), s.spr_writes.clone());
        self.executed = s.executed.iter().copied().collect();
        self.tick_pending = s.tick_pending;
        self.cache.clear();
    }
}

impl Default for Cpu {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reset_state_and_return_from() {
        let mut c = Cpu::new();
        assert_eq!((c.pc, c.sprs.sorted()), (0x100, vec![(0x11, 1)]));
        c.r[9] = 0x1234;
        assert_eq!(c.return_from(0xAB), 0x1234);
        assert_eq!((c.r[3], c.r[4], c.r[31]), (0xAB, 0x5A5A_0004, 0x5A5A_001F));
    }

    #[test]
    fn state_round_trips() {
        let mut c = Cpu::new();
        c.r[5] = 9;
        c.set_spr(Spr(0x2000), 3).unwrap();
        let s = c.state();
        c.r[5] = 0;
        c.restore(&s);
        assert_eq!((c.r[5], c.spr(Spr(0x2000))), (9, Ok(3)));
    }
}
