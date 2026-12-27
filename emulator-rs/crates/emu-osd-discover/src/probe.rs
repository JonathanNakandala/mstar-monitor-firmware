//! The hook probe: a read-only hook at each candidate function that counts calls, tags each with the walk phase, and keeps the
//! first `cap` argument records (r3 to r6, and 24 bytes behind each argument that points at memory). It never writes and
//! always lets the firmware run on.

use emu_aeon_exec::{CpuMemory, HookAction};
use emu_core::Addr;
use emu_machine::Machine;
use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::rc::Rc;

/// Bytes kept behind each argument that points at memory.
pub const PEEK: usize = 24;

/// One call: the walk phase it happened in, the four argument registers, and what they point at.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Sample {
    /// Phase index (see `walk::Phase`).
    pub phase: u32,
    /// r3 to r6 at the entry.
    pub args: [u32; 4],
    /// The 24 bytes at each argument, when it points at readable memory.
    pub mem: [Option<Vec<u8>>; 4],
}

/// What one hooked function did.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Stat {
    /// Calls in total.
    pub calls: u64,
    /// Calls per phase.
    pub by_phase: BTreeMap<u32, u64>,
    /// The first calls.
    pub samples: Vec<Sample>,
}

/// The installed hooks and what they collected.
pub struct Probe {
    phase: Rc<Cell<u32>>,
    stats: Rc<RefCell<BTreeMap<u32, Stat>>>,
    pcs: Vec<u32>,
}

fn peek(mem: &mut dyn CpuMemory, v: u32) -> Option<Vec<u8>> {
    // Below the first RAM page and in register space nothing is read.
    if !(0x1000..0xa000_0000).contains(&v) {
        return None;
    }
    let mut b = vec![0u8; PEEK];
    mem.fetch(Addr::new(v), &mut b).ok().map(|()| b)
}

impl Probe {
    /// Hooks every address in `pcs` that has no hook yet; keeps `cap` samples per function.
    pub fn install(m: &mut Machine, pcs: &[u32], cap: usize) -> Self {
        let phase = Rc::new(Cell::new(0));
        let stats: Rc<RefCell<BTreeMap<u32, Stat>>> = Rc::default();
        let mut done = Vec::new();
        let fresh: Vec<u32> = pcs.iter().copied().filter(|&p| !m.has_hook(p)).collect();
        for pc in fresh {
            let (ph, st) = (phase.clone(), stats.clone());
            m.cpu.add_hook(
                pc,
                Box::new(move |c, mem| {
                    let p = ph.get();
                    let mut all = st.borrow_mut();
                    let s = all.entry(pc).or_default();
                    s.calls += 1;
                    *s.by_phase.entry(p).or_insert(0) += 1;
                    if s.samples.len() < cap {
                        let args = [c.r[3], c.r[4], c.r[5], c.r[6]];
                        let mem = args.map(|a| peek(mem, a));
                        s.samples.push(Sample { phase: p, args, mem });
                    }
                    Ok(HookAction::Run)
                }),
            );
            done.push(pc);
        }
        Self { phase, stats, pcs: done }
    }

    /// Tags the calls that follow with phase `p`.
    pub fn set_phase(&self, p: u32) {
        self.phase.set(p);
    }

    /// What each hooked function collected (functions never called are absent).
    #[must_use]
    pub fn stats(&self) -> BTreeMap<u32, Stat> {
        self.stats.borrow().clone()
    }

    /// Removes the hooks.
    pub fn remove(&self, m: &mut Machine) {
        for &pc in &self.pcs {
            m.remove_hook(pc);
        }
    }
}
