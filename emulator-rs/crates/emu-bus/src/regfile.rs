//! The hardware register space behind 0xa0000000: strict table, latch, rules, ports.

use crate::rules::{PollGuard, RegisterRule, RuleCtx};
use crate::{Kind, LatchView, RegBits, Region, StrictMode, StrictTable, XC_BANK, XcLatch, map};
use emu_core::{EmuResult, Width};
use std::collections::{BTreeMap, BTreeSet, HashSet};

/// A behaviour model that owns whole addresses and bypasses the table and the latch: an I2C
/// master, the DDC engine and so on. Addresses are absolute. One byte is the exception: a write of the XC sub-bank
/// select ([`XC_BANK`]) is latched even when a port takes it, or the latch would file every other register of the
/// window under the sub-bank selected before.
pub trait MmioPort {
    /// True if this port serves the access starting at `addr`.
    fn owns(&self, addr: u32) -> bool;
    /// Loads `size` bytes.
    ///
    /// # Errors
    /// Whatever the port refuses.
    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32>;
    /// Stores `size` bytes.
    ///
    /// # Errors
    /// Whatever the port refuses.
    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()>;
    /// True for a port that a caller added and may take off again ([`RegisterFile::remove_removable_ports`]); the
    /// machine's own ports keep the default `false`.
    fn removable(&self) -> bool {
        false
    }
    /// What this model is, for reports.
    fn label(&self) -> &'static str {
        "device model"
    }
}

/// Python `devices.Bus` as a [`Region`] of [`map::MMIO_SIZE`] bytes. Read order: ports; strict check;
/// read-before-write note; poll count; rule answers (status words, DMA); the poll limit; the latched value; the input
/// signal overlay; strobe masks. Write order: ports; strict check; poll reset; latch; rule hooks (remap, DMA start).
pub struct RegisterFile {
    pub(crate) strict: StrictMode,
    pub(crate) latch: XcLatch,
    pub(crate) rules: Vec<Box<dyn RegisterRule>>,
    pub(crate) special: HashSet<u32>,
    pub(crate) ports: Vec<Box<dyn MmioPort>>,
    pub(crate) signal: BTreeMap<u32, u8>,
    pub(crate) declared: BTreeSet<u32>,
    pub(crate) polls: PollGuard,
    pub(crate) read_before_write: BTreeSet<u32>,
    pub(crate) phase: String,
    // Fast path: bit sets in front of the ordered records, and the signal's address span. The records stay the truth.
    pub(crate) special_bits: RegBits,
    pub(crate) ruled: RegBits,
    pub(crate) any_rule_unbounded: bool,
    pub(crate) rbw_bits: RegBits,
    pub(crate) signal_span: Option<(u32, u32)>,
}

impl RegisterFile {
    /// A register file with strict mode over `table`, in learn mode if `learn`, with these rules.
    #[must_use]
    pub fn new(table: StrictTable, learn: bool, rules: Vec<Box<dyn RegisterRule>>) -> Self {
        let special: HashSet<u32> = rules.iter().flat_map(|r| r.special()).collect();
        let mut file = Self {
            strict: StrictMode::new(table, learn),
            latch: XcLatch::new(),
            rules,
            special,
            ports: Vec::new(),
            signal: BTreeMap::new(),
            declared: BTreeSet::new(),
            polls: PollGuard::default(),
            read_before_write: BTreeSet::new(),
            phase: "stage1".to_owned(),
            special_bits: RegBits::default(),
            ruled: RegBits::default(),
            any_rule_unbounded: false,
            rbw_bits: RegBits::default(),
            signal_span: None,
        };
        file.index_rules();
        file
    }

    /// Adds a rule after the boot rules (a scenario attached at run time). Its `special` addresses need no table entry.
    pub fn add_rule(&mut self, rule: Box<dyn RegisterRule>) {
        self.special.extend(rule.special());
        self.rules.push(rule);
        self.index_rules();
        self.strict.reset_fast();
    }

    /// Adds a port; the first port that owns an address serves it.
    pub fn add_port(&mut self, port: Box<dyn MmioPort>) {
        self.ports.push(port);
    }

    /// Takes off every port that says it is removable (the caller's own); returns how many.
    pub fn remove_removable_ports(&mut self) -> usize {
        let before = self.ports.len();
        self.ports.retain(|p| !p.removable());
        before - self.ports.len()
    }

    /// Sets the boot phase label (recorded in learn mode, passed to rules).
    pub fn set_phase(&mut self, phase: &str) {
        phase.clone_into(&mut self.phase);
    }

    /// Input-signal overlay: these bytes override the latched value on reads.
    pub fn set_signal(&mut self, signal: BTreeMap<u32, u8>) {
        self.signal_span = signal.keys().next().zip(signal.keys().next_back()).map(|(lo, hi)| (*lo, *hi));
        self.signal = signal;
    }

    /// Bytes a board's events hold at a value: data the board declared, so a strict table without a row for one
    /// of them does not make the read a stray access. Applies while the byte is in the set; the table decides again
    /// once an event lets go. The input-signal rows are not part of this (the traces expect them to follow the table).
    pub fn set_declared(&mut self, addrs: BTreeSet<u32>) {
        self.declared = addrs;
    }

    /// The latched bytes.
    #[must_use]
    pub fn latch(&self) -> &XcLatch {
        &self.latch
    }

    /// Strict mode state (table, touched addresses).
    #[must_use]
    pub fn strict(&self) -> &StrictMode {
        &self.strict
    }

    /// Strict mode state, mutable.
    pub fn strict_mut(&mut self) -> &mut StrictMode {
        &mut self.strict
    }

    /// Addresses read before anything wrote them: reads of 0 there are pure assumptions.
    #[must_use]
    pub fn read_before_write(&self) -> &BTreeSet<u32> {
        &self.read_before_write
    }

    /// The input-signal overlay (byte address to value).
    #[must_use]
    pub fn signal(&self) -> &BTreeMap<u32, u8> {
        &self.signal
    }

    /// Sets latched bytes with no table check and no rule: the value a register holds before the firmware touches it
    /// (perturbation experiments, `guess-probe`). The machine's own runs never call it.
    pub fn preset(&mut self, addr: u32, size: u32, value: u32) {
        self.latch.store(addr, size, value);
    }

    /// The boot phase label.
    #[must_use]
    pub fn phase(&self) -> &str {
        &self.phase
    }

    /// Puts back what a machine snapshot saved: the latched bytes, the read-before-write note, the signal overlay and
    /// the phase. The poll counts are forgotten and the strict mode's
    /// touched-address record is left as it is (diagnostic only).
    pub fn restore_state(
        &mut self,
        latch: XcLatch,
        read_before_write: BTreeSet<u32>,
        signal: BTreeMap<u32, u8>,
        phase: &str,
    ) {
        self.latch = latch;
        self.rbw_bits.reset();
        for a in &read_before_write {
            if let Some(i) = RegBits::index(*a) {
                self.rbw_bits.set(i);
            }
        }
        self.read_before_write = read_before_write;
        self.set_signal(signal);
        self.polls.reset();
        phase.clone_into(&mut self.phase);
    }

    fn cx<'a>(latch: &'a XcLatch, phase: &'a str) -> RuleCtx<'a> {
        RuleCtx { latch, phase }
    }

    /// A load at absolute address `addr` of `size` (1, 2 or 4) bytes.
    ///
    /// # Errors
    /// `UnknownRegister` in strict mode, `Stuck` past the poll limit, or what a rule or port refuses.
    pub fn read_at(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        if let Some(p) = self.ports.iter_mut().find(|p| p.owns(addr)) {
            return p.read(addr, size);
        }
        let (special, plain) = if self.strict.is_fast(addr, Kind::Read) {
            (false, true)
        } else {
            let special = self.is_special(addr);
            let noted = self.strict.note(addr, Kind::Read, special, &self.latch, &self.phase);
            // A byte an event holds is data the board declared: a table without a row for it is not a stray access.
            let overlaid =
                matches!(noted, Err(emu_core::EmuError::UnknownRegister(_))) && self.declared.contains(&addr);
            if !overlaid {
                noted?;
            }
            let plain = self.is_plain(addr);
            if !special && plain && !overlaid {
                self.strict.mark_fast(addr, Kind::Read);
            }
            (special, plain)
        };
        if !special && (0..size).any(|i| !self.latch.contains(addr.wrapping_add(i))) {
            self.note_read_before_write(addr);
        }
        let count = self.polls.hit(addr);
        if !plain {
            let cx = Self::cx(&self.latch, &self.phase);
            for rule in &mut self.rules {
                if let Some(v) = rule.read(addr, size, &cx)? {
                    return Ok(v);
                }
            }
        }
        PollGuard::check(addr, count)?;
        let mut value = self.latch.latched(addr, size);
        if self.signal_span.is_some_and(|(lo, hi)| addr <= hi && addr.wrapping_add(size) > lo) {
            for i in 0..size {
                if let Some(b) = self.signal.get(&addr.wrapping_add(i)) {
                    value = value & !(0xFF << (8 * i)) | u32::from(*b) << (8 * i);
                }
            }
        }
        if plain {
            return Ok(value);
        }
        let cx = Self::cx(&self.latch, &self.phase);
        let mask = self.rules.iter().fold(0, |m, r| m | r.clear_mask(addr, size, &cx));
        Ok(value & !mask)
    }

    /// A store at absolute address `addr` of `size` bytes.
    ///
    /// # Errors
    /// `UnknownRegister` in strict mode (nothing latched), or what a rule or port refuses (value already latched).
    pub fn write_at(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        if let Some(p) = self.ports.iter_mut().find(|p| p.owns(addr)) {
            if let Some(i) = XC_BANK.checked_sub(addr).filter(|i| *i < size) {
                self.latch.store(XC_BANK, 1, value >> (8 * i));
            }
            return p.write(addr, size, value);
        }
        let plain = if self.strict.is_fast(addr, Kind::Write) {
            true
        } else {
            let special = self.is_special(addr);
            self.strict.note(addr, Kind::Write, special, &self.latch, &self.phase)?;
            let plain = self.is_plain(addr);
            if !special && plain {
                self.strict.mark_fast(addr, Kind::Write);
            }
            plain
        };
        self.polls.reset();
        self.latch.store(addr, size, value);
        if plain {
            return Ok(());
        }
        let cx = RuleCtx { latch: &self.latch, phase: &self.phase };
        for rule in &mut self.rules {
            rule.write(addr, size, value, &cx)?;
        }
        Ok(())
    }
}

impl Region for RegisterFile {
    fn size(&self) -> u32 {
        map::MMIO_SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        self.read_at(map::MMIO.get() + offset, width.bytes() as u32)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        self.write_at(map::MMIO.get() + offset, width.bytes() as u32, value)
    }
}

impl std::fmt::Debug for RegisterFile {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RegisterFile").field("phase", &self.phase).field("latched", &self.latch).finish_non_exhaustive()
    }
}
