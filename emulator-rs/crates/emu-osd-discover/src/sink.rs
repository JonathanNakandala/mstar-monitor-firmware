//! Hardware sinks: registers the application writes in key phases and not while idle. When no function of the Dell draw shape
//! is found, this is the other end of the OSD path: the 2D engine's command port and the OSD plane's registers are written when
//! the menu draws, so the register log of the walk names them and the function of the first write is a lead.

use crate::code::Code;
use crate::walk::{At, Phase};
use emu_machine::Machine;
use std::collections::BTreeMap;

/// A register bank (256 bytes) written in key phases and never while idle.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Sink {
    /// Register address.
    pub addr: u32,
    /// Stores in key phases.
    pub key_writes: u64,
    /// Loads in key phases.
    pub key_reads: u64,
    /// Stores in the idle windows (0 for every bank listed).
    pub idle_writes: u64,
    /// Registers of the bank written in key phases.
    pub regs: u32,
    /// pc of the block of the first store (in the first key phase that wrote it).
    pub first_pc: u32,
    /// Entry of the function holding `first_pc`, if the code scan has one.
    pub func: Option<u32>,
}

/// Collects the register log per phase.
#[derive(Default)]
pub struct SinkWatch {
    key: BTreeMap<u32, (u64, u64, u32)>,
    idle: BTreeMap<u32, u64>,
}

impl SinkWatch {
    /// Switches the register log on.
    pub fn start(m: &mut Machine) {
        m.set_register_log(true);
    }

    /// Call at every phase boundary: a start clears the log; an end adds the phase's accesses to its class.
    pub fn feed(&mut self, m: &mut Machine, phases: &[Phase], phase: u32, at: At) {
        let Some(ph) = phases.get(phase as usize) else { return };
        match at {
            At::Start => m.clear_register_log(),
            At::Held => {}
            At::End if ph.label == "settle" => m.clear_register_log(),
            At::End => {
                for (a, u) in m.register_log() {
                    if ph.key {
                        let e = self.key.entry(a).or_insert((0, 0, 0));
                        if e.0 == 0 && u.writes > 0 {
                            e.2 = u.first_pc;
                        }
                        e.0 += u.writes;
                        e.1 += u.reads;
                    } else {
                        *self.idle.entry(a).or_insert(0) += u.writes;
                    }
                }
                m.clear_register_log();
            }
        }
    }

    /// The `top` 256-byte register banks with most key-phase stores, among those with no store at all in the idle windows.
    /// `addr` is the register of the bank with most stores and `regs` counts the registers written.
    #[must_use]
    pub fn rank(&self, code: &Code, top: usize) -> Vec<Sink> {
        let mut banks: BTreeMap<u32, Sink> = BTreeMap::new();
        for (a, (w, r, pc)) in self.key.iter().filter(|(_, (w, ..))| *w > 0) {
            let e = banks.entry(a >> 8).or_insert(Sink {
                addr: *a,
                key_writes: 0,
                key_reads: 0,
                idle_writes: 0,
                regs: 0,
                first_pc: *pc,
                func: None,
            });
            e.key_writes += w;
            e.key_reads += r;
            e.regs += 1;
            e.idle_writes += self.idle.get(a).copied().unwrap_or(0);
        }
        let mut v: Vec<Sink> = banks.into_values().filter(|b| b.idle_writes == 0 && b.key_writes >= 8).collect();
        for b in &mut v {
            b.func = code.funcs.iter().rev().find(|f| f.start <= b.first_pc).map(|f| f.start);
        }
        v.sort_by(|a, b| b.key_writes.cmp(&a.key_writes).then(a.addr.cmp(&b.addr)));
        v.truncate(top);
        v
    }
}
