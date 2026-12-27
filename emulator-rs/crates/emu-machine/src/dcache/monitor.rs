//! What the observed path feeds in: the core's loads and stores, its cache instructions and the engines' accesses.

use super::model::{Hw, Model};
use super::report::{DcacheReport, Traffic};
use emu_aeon_decode::{CacheInsn, CacheOp, Insn, LineOp, SprInsn};
use emu_bus::{MapControl, SharedRam};
use std::collections::BTreeMap;

/// The status register and its data-cache enable bit (DCE).
const SR: u32 = 0x11;
const SR_DCE: u32 = 0x8;
/// Name of the uncached alias as an engine.
const UNCACHED: &str = "cpu-uncached";

pub(crate) struct Monitor {
    model: Model,
    dram: SharedRam,
    control: MapControl,
    /// Loads and stores of the instruction running now: `(write, address, size)`.
    pending: Vec<(bool, u32, u32)>,
    traffic: Traffic,
    cpu_accesses: (u64, u64),
    cache_ops: BTreeMap<&'static str, u64>,
    instructions: u64,
    scanout: Vec<(u32, u32)>,
    /// SR[DCE]: the boot runs with the data cache off until the application's start-up code turns it on.
    enabled: bool,
}

impl Monitor {
    pub(crate) fn new(dram: SharedRam, control: MapControl, sr: u32, scanout: Vec<(u32, u32)>) -> Self {
        dram.set_hw_log(true);
        // what was logged before the start is not this checker's
        drop(dram.take_hw());
        Self {
            model: Model::new(),
            dram,
            control,
            pending: Vec::new(),
            traffic: Traffic::new(),
            cpu_accesses: (0, 0),
            cache_ops: BTreeMap::new(),
            instructions: 0,
            scanout,
            enabled: sr & SR_DCE != 0,
        }
    }

    pub(crate) fn access(&mut self, write: bool, addr: u32, size: u32) {
        self.pending.push((write, addr, size));
    }

    /// One completed instruction: its data accesses, then its cache operation, then what it made the engines do.
    pub(crate) fn insn(&mut self, insn: &Insn, pc: u32, r: &[u32; 32]) {
        self.instructions += 1;
        let icount = self.instructions;
        let mut pending = std::mem::take(&mut self.pending);
        for (write, addr, size) in pending.drain(..) {
            self.core_access(write, addr, size, pc, icount);
        }
        self.pending = pending;
        match insn {
            Insn::Cache(op) => self.maintenance(op, pc, r),
            Insn::Spr(op) => self.status(op, r),
            _ => {}
        }
        for a in self.dram.take_hw() {
            self.note_traffic(a.by, a.write, a.len);
            self.model.hw(a.write, a.start & 0x0FFF_FFFF, a.len, Hw { by: a.by, pc, icount });
        }
    }

    fn core_access(&mut self, write: bool, addr: u32, size: u32, pc: u32, icount: u64) {
        match addr >> 28 {
            // under execute-in-place low loads read the flash, not DRAM
            0 if self.enabled && (write || !self.control.xip()) => {
                if write {
                    self.cpu_accesses.1 += 1;
                } else {
                    self.cpu_accesses.0 += 1;
                }
                self.model.cpu(write, addr, size, pc, icount);
            }
            8 => {
                self.note_traffic(UNCACHED, write, size);
                self.model.hw(write, addr & 0x0FFF_FFFF, size, Hw { by: UNCACHED, pc, icount });
            }
            _ => {}
        }
    }

    /// Follows stores to SR.
    fn status(&mut self, op: &SprInsn, r: &[u32; 32]) {
        let reg = |i: usize| if i == 0 { 0 } else { r.get(i).copied().unwrap_or(0) };
        let (number, value) = match op {
            SprInsn::Mtspr { ra, rb, spr } => (reg(ra.index()).wrapping_add(u32::from(spr.0)), reg(rb.index())),
            SprInsn::Mtspr1 { rb, spr } => (u32::from(spr.0), reg(rb.index())),
            SprInsn::Mfspr { .. } | SprInsn::Mfspr1 { .. } => return,
        };
        if number == SR {
            self.enabled = value & SR_DCE != 0;
        }
    }

    fn note_traffic(&mut self, by: &'static str, write: bool, len: u32) {
        let t = self.traffic.entry(by).or_default();
        if write {
            t.1 += 1;
        } else {
            t.0 += 1;
        }
        t.2 += u64::from(len);
    }

    fn maintenance(&mut self, op: &CacheInsn, pc: u32, r: &[u32; 32]) {
        let address = |ra: usize, off: i32| r.get(ra).copied().unwrap_or(0).wrapping_add_signed(off);
        let name = match op {
            CacheInsn::Range { op, ra, off } => {
                let at = address(ra.index(), *off) & 0x0FFF_FFFF;
                match op {
                    // a prefetch brings the line in
                    CacheOp::Prefetch => {
                        self.model.cpu(false, at & !15, 0, 0, 0);
                        "prefetch"
                    }
                    CacheOp::Flush => {
                        self.model.address(at, true, false, pc, self.enabled);
                        "flush"
                    }
                    CacheOp::Invalidate => {
                        self.model.address(at, false, true, pc, self.enabled);
                        "invalidate"
                    }
                    CacheOp::FlushInvalidate => {
                        self.model.address(at, true, true, pc, self.enabled);
                        "flush_invalidate"
                    }
                }
            }
            CacheInsn::Line { op, ra, off, sel } => {
                let at = address(ra.index(), *off);
                let (flush, invalidate, name) = match op {
                    LineOp::Flush => (true, false, "flush_line"),
                    LineOp::Invalidate => (false, true, "invalidate_line"),
                    LineOp::FlushInvalidate => (true, true, "flush_invalidate_line"),
                };
                self.model.way(at, *sel, flush, invalidate, pc, self.enabled);
                name
            }
            CacheInsn::SyncWriteBuffer => "syncwritebuffer",
        };
        *self.cache_ops.entry(name).or_default() += 1;
    }

    /// The nested tick delivery starts or ends.
    pub(crate) fn tick(&mut self) {
        self.pending.clear();
    }

    pub(crate) fn restored(&mut self) {
        self.pending.clear();
        drop(self.dram.take_hw());
        self.model.clear();
    }

    pub(crate) fn report(&mut self) -> DcacheReport {
        // a scan-out range is judged on a copy of the counts, so that asking twice reports the same
        let before = self.model.findings.clone();
        for (lo, hi) in self.scanout.clone() {
            self.model.scanout(lo, hi);
        }
        let report = DcacheReport {
            findings: self.model.findings.list(),
            dropped: self.model.findings.dropped(),
            traffic: self.traffic.clone(),
            cpu_accesses: self.cpu_accesses,
            cache_ops: self.cache_ops.clone(),
            discarded_by_cache_init: self.model.init_discarded,
        };
        self.model.findings = before;
        report
    }
}

impl Drop for Monitor {
    fn drop(&mut self) {
        self.dram.set_hw_log(false);
    }
}
