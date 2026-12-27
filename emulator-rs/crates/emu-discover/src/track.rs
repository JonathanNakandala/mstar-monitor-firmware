//! The bookkeeping of the run: unknown reads (first occurrence and repeats), unknown writes, which addresses were written.

use crate::context::{WINDOW, analyze_from};
use crate::model::{Class, UnknownRead};
use crate::run::UnknownWrite;
use emu_aeon_decode::{BranchInsn, Insn, MemInsn, decode};
use emu_bus::{Kind, StrictTable};
use emu_core::Addr;
use emu_machine::Machine;
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// Reads of one register at one pc from which a poll is listed in the summary.
const POLLED_MIN: u64 = 64;

/// One decoded instruction: address, instruction, length.
pub(crate) type Decoded = (u32, Insn, usize);

/// Decoded code by address (the executed code is read from the machine the first time it is seen).
#[derive(Default)]
pub(crate) struct Code {
    one: HashMap<u32, (Insn, usize)>,
    blocks: HashMap<u32, Vec<Decoded>>,
}

impl Code {
    /// The instruction at `pc`.
    pub(crate) fn at(&mut self, m: &Machine, pc: u32) -> Option<(Insn, usize)> {
        if let Some(hit) = self.one.get(&pc) {
            return Some(hit.clone());
        }
        let bytes = m.read_memory(pc, 4).or_else(|_| m.read_memory(pc, 2)).ok()?;
        let (insn, len) = decode(Addr::new(pc), &bytes).ok()?;
        self.one.insert(pc, (insn.clone(), len));
        Some((insn, len))
    }

    /// The straight-line instructions a block starting at `pc` can run (up to 64, ending at an unconditional jump).
    pub(crate) fn block(&mut self, m: &Machine, pc: u32) -> Vec<Decoded> {
        if let Some(b) = self.blocks.get(&pc) {
            return b.clone();
        }
        let (mut out, mut at) = (Vec::new(), pc);
        while out.len() < 64 {
            let Some((insn, len)) = self.at(m, at) else { break };
            let stop = matches!(insn, Insn::Branch(BranchInsn::Jump { .. } | BranchInsn::JumpReg { .. }));
            out.push((at, insn, len));
            at = at.wrapping_add(len as u32);
            if stop {
                break;
            }
        }
        self.blocks.insert(pc, out.clone());
        out
    }
}

/// Where an access happened.
pub(crate) struct Site {
    pub(crate) pc: u32,
    pub(crate) icount: u64,
    pub(crate) phase: &'static str,
    pub(crate) isr: bool,
    pub(crate) exact: bool,
    /// Where the innermost call returns to.
    pub(crate) ret: Option<u32>,
}

/// What the run has seen.
pub(crate) struct Tracker<'a> {
    base: &'a StrictTable,
    pub(crate) reads: Vec<UnknownRead>,
    pub(crate) writes: Vec<UnknownWrite>,
    pub(crate) phases: Vec<String>,
    index: BTreeMap<u32, usize>,
    windex: BTreeMap<u32, usize>,
    sites: HashMap<(u32, u32, u32), u64>,
    written: BTreeSet<u32>,
    pub(crate) poll_stop: u64,
    pub(crate) blocked: Option<(u32, u32)>,
    /// Polls that read one register at one pc many times and did not stop the run: `(address, pc, reads)` (D2).
    pub(crate) polled: Vec<(u32, u32, u64)>,
}

impl<'a> Tracker<'a> {
    pub(crate) fn new(base: &'a StrictTable, poll_stop: u64) -> Self {
        Self {
            base,
            reads: Vec::new(),
            writes: Vec::new(),
            phases: Vec::new(),
            index: BTreeMap::new(),
            windex: BTreeMap::new(),
            sites: HashMap::new(),
            written: BTreeSet::new(),
            poll_stop,
            blocked: None,
            polled: Vec::new(),
        }
    }

    /// One access. `(address, size, write, value)`.
    pub(crate) fn access(&mut self, m: &Machine, code: &mut Code, site: &Site, a: (u32, u8, bool, Option<u32>)) {
        let (address, size, write, value) = a;
        if write {
            self.written.insert(address);
            if !self.base.allows(address, Kind::Write, 0) {
                let i = *self.windex.entry(address).or_insert_with(|| {
                    self.writes.push(UnknownWrite {
                        address,
                        pc: site.pc,
                        icount: site.icount,
                        count: 0,
                        phase: site.phase.to_owned(),
                    });
                    self.writes.len() - 1
                });
                if let Some(w) = self.writes.get_mut(i) {
                    w.count += 1;
                }
            }
            return;
        }
        let value = value.unwrap_or(0);
        if self.base.allows(address, Kind::Read, 0) {
            // A row exists, but a site that reads it this often is a poll the latch does not satisfy: the blocker.
            if site.isr || !site.exact || self.index.contains_key(&address) {
                return;
            }
            let n = self.sites.entry((address, site.pc, site.ret.unwrap_or(0))).or_insert(0);
            *n += 1;
            if *n >= self.poll_stop && self.blocked.is_none() {
                let n = *n;
                self.push_read(m, code, site, (address, size, value), true);
                if let Some(r) = self.reads.last_mut() {
                    (r.count_at_pc, r.count, r.stalled) = (n, n, true);
                }
                self.blocked = Some((address, site.pc));
            }
            return;
        }
        if let Some(r) = self.index.get(&address).and_then(|i| self.reads.get_mut(*i)) {
            r.count += 1;
            r.last_value = value;
            if site.isr {
            } else if r.pc == site.pc && r.caller == site.ret {
                r.count_at_pc += 1;
            } else {
                let n = self.sites.entry((address, site.pc, site.ret.unwrap_or(0))).or_insert(0);
                *n += 1;
                if *n >= crate::classify::POLL_REPEATS && r.count_at_pc < crate::classify::POLL_REPEATS && site.exact {
                    // The read is repeated at another site: that site is the poll, not the first read.
                    r.other_pcs.retain(|p| *p != site.pc);
                    r.other_pcs.insert(0, r.pc);
                    r.other_pcs.truncate(8);
                    (r.pc, r.count_at_pc, r.caller) = (site.pc, *n, site.ret);
                    (r.context, r.usage) = neighbourhood(m, code, site.pc, site.ret, size);
                } else if r.other_pcs.len() < 8 && !r.other_pcs.contains(&site.pc) {
                    r.other_pcs.push(site.pc);
                }
            }
            if r.count_at_pc >= self.poll_stop && self.blocked.is_none() {
                r.stalled = true;
                self.blocked = Some((r.address, r.pc));
            }
            return;
        }
        self.push_read(m, code, site, (address, size, value), false);
    }

    fn push_read(
        &mut self,
        m: &Machine,
        code: &mut Code,
        site: &Site,
        (address, size, value): (u32, u8, u32),
        row_exists: bool,
    ) {
        let (context, usage) = if site.exact && !site.isr {
            neighbourhood(m, code, site.pc, site.ret, size)
        } else {
            (Vec::new(), Default::default())
        };
        self.index.insert(address, self.reads.len());
        self.phases.push(site.phase.to_owned());
        self.reads.push(UnknownRead {
            seq: self.reads.len() as u32 + 1,
            address,
            width: size,
            pc: site.pc,
            icount: site.icount,
            caller: site.ret,
            in_isr: site.isr,
            exact: site.exact && !site.isr,
            row_exists,
            stalled: false,
            count: 1,
            count_at_pc: 1,
            other_pcs: Vec::new(),
            value,
            last_value: value,
            written: self.written.contains(&address),
            context,
            usage,
            class: Class::Unknown,
        });
    }

    /// Final flags of every read.
    pub(crate) fn finish(&mut self) {
        let stalled = self.blocked;
        let mut seen: Vec<(u32, u32, u64)> = self
            .sites
            .iter()
            .filter(|((a, pc, _), n)| {
                self.base.allows(*a, Kind::Read, 0) && stalled != Some((*a, *pc)) && **n >= POLLED_MIN
            })
            .map(|((a, pc, _), n)| (*a, *pc, *n))
            .collect();
        seen.extend(
            self.reads
                .iter()
                .filter(|r| !r.stalled && r.count_at_pc >= POLLED_MIN)
                .map(|r| (r.address, r.pc, r.count_at_pc)),
        );
        // The same site reached from several callers counts once, with its largest count.
        seen.sort_by_key(|p| (p.0, p.1, std::cmp::Reverse(p.2)));
        seen.dedup_by_key(|p| (p.0, p.1));
        seen.sort_by_key(|p| std::cmp::Reverse(p.2));
        seen.truncate(8);
        self.polled = seen;
        for r in &mut self.reads {
            r.written |= self.written.contains(&r.address);
            r.class = crate::classify::class_of(r);
        }
    }
}

/// The load at `pc` and the instructions after it up to the next branch, as text lines, and what the code does with the
/// value. A load that is followed by a return before any test is a getter: the code after the call (`ret`) is followed too.
fn neighbourhood(
    m: &Machine,
    code: &mut Code,
    pc: u32,
    ret: Option<u32>,
    size: u8,
) -> (Vec<String>, crate::testexpr::Use) {
    let Some((first, len)) = code.at(m, pc) else { return (Vec::new(), Default::default()) };
    let mut lines = vec![format!("{pc:#x}  {first}")];
    let (mut after, mut at, mut ended, mut tail) = (Vec::new(), pc.wrapping_add(len as u32), false, 0);
    let mut chained = false;
    for _ in 0..WINDOW {
        let Some((insn, l)) = code.at(m, at) else { break };
        let is_ret = matches!(&insn, Insn::Branch(BranchInsn::JumpReg { link: false, .. }));
        if !ended || tail < 2 {
            lines.push(format!("{at:#x}  {insn}"));
        }
        if ended {
            tail += 1;
        }
        ended |= matches!(&insn, Insn::Branch(b) if !matches!(b, BranchInsn::Jump { link: true, .. }));
        after.push((at, insn));
        at = at.wrapping_add(l as u32);
        if is_ret && !chained {
            let Some(back) = ret else { break };
            lines.push(format!("  -- returns to {back:#x} --"));
            (at, ended, tail, chained) = (back, false, 0, true);
            continue;
        }
        if tail >= 3 {
            break;
        }
    }
    let usage = match first {
        Insn::Mem(MemInsn::Load { rd, width, signed, .. }) if width.bytes() == usize::from(size) => {
            analyze_from(pc, (rd, u32::from(size), signed), &after, if chained { ret } else { None })
        }
        _ => Default::default(),
    };
    (lines, usage)
}
