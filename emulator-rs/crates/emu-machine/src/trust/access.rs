//! Where a loaded value came from, what a register store reaches, and the data-flow marks of assumed values.

use crate::board::Board;
use crate::events::check_row;
use emu_aeon_decode::{Insn, MemInsn, reg_use};
use emu_bus::{Kind, RegProbe, RegisterFile};
use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::rc::Rc;

const MMIO: std::ops::Range<u32> = 0xA000_0000..0xA100_0000;
const UNCACHED: std::ops::Range<u32> = 0x8000_0000..0x9000_0000;
const FILL: u8 = 0x5A;
/// The most distinct addresses kept per table.
const CAP: usize = 4096;

/// What kind of thing answered a register read.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Source {
    NeverWritten,
    PartlyWritten,
    Fixed,
    Overlay,
    Sequence,
    Rule,
    Device,
    Latched,
    Refused,
}

impl Source {
    pub(super) fn assumed(self) -> bool {
        self != Self::Latched
    }

    pub(super) fn name(self) -> &'static str {
        match self {
            Self::NeverWritten => "never-written",
            Self::PartlyWritten => "partly-written",
            Self::Fixed => "fixed-constant",
            Self::Overlay => "event-overlay",
            Self::Sequence => "event-sequence",
            Self::Rule => "rule",
            Self::Device => "device-model",
            Self::Latched => "latched",
            Self::Refused => "refused-span",
        }
    }
}

pub(super) struct Read {
    pub(super) source: Source,
    pub(super) value: u32,
    pub(super) vary: bool,
    pub(super) count: u64,
    pub(super) in_range: bool,
    pub(super) pc: u32,
    /// Rows, rule names and the port label, taken at the first read.
    pub(super) probe: RegProbe,
}

pub(super) struct Write {
    pub(super) refused: bool,
    pub(super) count: u64,
    pub(super) last: u32,
    pub(super) pc: u32,
    pub(super) read_back: bool,
    pub(super) probe: RegProbe,
}

/// A RAM word read in scope.
pub(super) struct Ram {
    pub(super) pc: u32,
    pub(super) count: u64,
    /// The assumed register the value was copied from.
    pub(super) mark: Option<u32>,
    pub(super) fill: bool,
}

struct Pending {
    write: bool,
    addr: u32,
    size: u32,
    value: u32,
}

pub(crate) struct Accesses {
    regs: Rc<RefCell<RegisterFile>>,
    /// The board's `fixed_reads` addresses.
    fixed: BTreeSet<u32>,
    board: String,
    pending: Vec<Pending>,
    /// Per register: the assumed register address its value was derived from.
    pub(super) marks: [Option<u32>; 32],
    ram_marks: HashMap<u32, u32>,
    pub(super) reads: BTreeMap<(u32, u32), Read>,
    pub(super) writes: BTreeMap<(u32, u32), Write>,
    pub(super) ram: BTreeMap<u32, Ram>,
    refused: BTreeMap<u32, bool>,
    /// Addresses of writes made in scope (to say which were read back).
    written: BTreeSet<u32>,
    pub(super) truncated: bool,
}

fn mask(size: u32) -> u32 {
    if size >= 4 { u32::MAX } else { (1 << (8 * size)) - 1 }
}

fn ram_word(addr: u32) -> u32 {
    let a = if UNCACHED.contains(&addr) { addr - UNCACHED.start } else { addr };
    a & !3
}

impl Accesses {
    pub(super) fn new(regs: Rc<RefCell<RegisterFile>>, board: &Board) -> Self {
        Self {
            regs,
            fixed: board.fixed_reads.iter().map(|(a, _)| *a).collect(),
            board: board.id.clone(),
            pending: Vec::new(),
            marks: [None; 32],
            ram_marks: HashMap::new(),
            reads: BTreeMap::new(),
            writes: BTreeMap::new(),
            ram: BTreeMap::new(),
            refused: BTreeMap::new(),
            written: BTreeSet::new(),
            truncated: false,
        }
    }

    /// A successful load or store of the instruction now running.
    pub(crate) fn access(&mut self, write: bool, addr: u32, size: u32, value: u32) {
        self.pending.push(Pending { write, addr, size, value: value & mask(size) });
    }

    pub(super) fn drop_pending(&mut self) {
        self.pending.clear();
    }

    pub(super) fn forget(&mut self) {
        self.pending.clear();
        self.marks = [None; 32];
        self.ram_marks.clear();
    }

    fn is_refused(&mut self, addr: u32) -> bool {
        let board = &self.board;
        *self.refused.entry(addr).or_insert_with(|| check_row(board, addr).is_err())
    }

    /// Attributes the instruction's accesses and moves the marks.
    pub(super) fn insn(&mut self, insn: &Insn, pc: u32, scope: bool, inside: bool) {
        let used = reg_use(insn);
        let pending = std::mem::take(&mut self.pending);
        let mut loaded = None;
        for p in &pending {
            if MMIO.contains(&p.addr) {
                if p.write {
                    self.register_write(p, pc, scope);
                } else {
                    loaded = self.register_read(p, pc, scope, inside).or(loaded);
                }
            } else if p.write {
                self.ram_write(insn, p);
            } else {
                loaded = self.ram_read(p, pc, scope).or(loaded);
            }
        }
        let value = match insn {
            Insn::Mem(MemInsn::Load { .. }) => loaded,
            Insn::Mem(_) => return,
            _ => loaded.or_else(|| used.reads.iter().find_map(|r| self.marks.get(usize::from(*r)).copied().flatten())),
        };
        for w in &used.writes {
            // r1 is the stack pointer: a mark on it would spread to every stack access
            if *w > 1
                && let Some(m) = self.marks.get_mut(usize::from(*w))
            {
                *m = value;
            }
        }
    }

    fn register_read(&mut self, p: &Pending, pc: u32, scope: bool, inside: bool) -> Option<u32> {
        let refused = self.is_refused(p.addr);
        let key = (p.addr, p.size);
        let first = scope && !self.reads.contains_key(&key);
        let probe = self.regs.borrow().probe(p.addr, p.size, Kind::Read, first);
        let expected = probe.latched & !probe.clear_mask & mask(p.size);
        let source = if refused {
            Source::Refused
        } else if let Some(label) = probe.port {
            if label == "event sequence" { Source::Sequence } else { Source::Device }
        } else if probe.overlay {
            Source::Overlay
        } else if self.fixed.contains(&p.addr) {
            Source::Fixed
        } else if p.value != expected {
            Source::Rule
        } else if probe.written == 0 {
            Source::NeverWritten
        } else if probe.written < p.size {
            Source::PartlyWritten
        } else {
            Source::Latched
        };
        if self.written.contains(&p.addr)
            && let Some(w) = self.writes.get_mut(&key)
        {
            w.read_back = true;
        }
        if scope {
            if let Some(e) = self.reads.get_mut(&key) {
                e.vary |= e.value != p.value;
                e.count += 1;
                e.in_range |= inside;
                // the weakest source seen wins: a value read once before the firmware wrote it stays reported
                if source.assumed() && !e.source.assumed() {
                    (e.source, e.value, e.pc) = (source, p.value, pc);
                }
            } else if self.reads.len() < CAP {
                let read = Read { source, value: p.value, vary: false, count: 1, in_range: inside, pc, probe };
                self.reads.insert(key, read);
            } else {
                self.truncated = true;
            }
        }
        (source.assumed() && !refused).then_some(p.addr)
    }

    fn register_write(&mut self, p: &Pending, pc: u32, scope: bool) {
        if !scope {
            return;
        }
        let refused = self.is_refused(p.addr);
        let key = (p.addr, p.size);
        self.written.insert(p.addr);
        if let Some(e) = self.writes.get_mut(&key) {
            e.count += 1;
            e.last = p.value;
        } else if self.writes.len() < CAP {
            let probe = self.regs.borrow().probe(p.addr, p.size, Kind::Write, true);
            let write = Write { refused, count: 1, last: p.value, pc, read_back: false, probe };
            self.writes.insert(key, write);
        } else {
            self.truncated = true;
        }
    }

    fn ram_write(&mut self, insn: &Insn, p: &Pending) {
        let data = match insn {
            Insn::Mem(MemInsn::Store { rb, .. }) => self.marks.get(rb.index()).copied().flatten(),
            _ => None,
        };
        match data {
            Some(from) => {
                self.ram_marks.insert(ram_word(p.addr), from);
            }
            // only a whole word clears a mark: a byte store leaves the rest of the word as it was
            None if p.size == 4 => {
                self.ram_marks.remove(&ram_word(p.addr));
            }
            None => {}
        }
    }

    fn ram_read(&mut self, p: &Pending, pc: u32, scope: bool) -> Option<u32> {
        let word = ram_word(p.addr);
        let mark = self.ram_marks.get(&word).copied();
        if scope {
            let fill = p.size >= 2 && p.value == u32::from_le_bytes([FILL; 4]) & mask(p.size);
            if let Some(e) = self.ram.get_mut(&word) {
                e.count += 1;
                e.mark = e.mark.or(mark);
                e.fill |= fill;
            } else if self.ram.len() < CAP * 4 {
                self.ram.insert(word, Ram { pc, count: 1, mark, fill });
            } else {
                self.truncated = true;
            }
        }
        mark
    }
}
