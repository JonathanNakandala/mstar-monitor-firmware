//! The line state machine. No eviction: a written line stays dirty until the code cleans it, a touched line stays held
//! until the code invalidates it. A least-recently-used list per set only annotates findings.
//!
//! The firmware's flush routine works by set and way (`bg.flush_line 0(r3),way`, ways 0..3), so a line's way is not
//! known: it counts as cleaned (or dropped) by these forms only once all four ways of its set were flushed (invalidated)
//! after its last write (first touch).

use super::report::{Findings, Kind};
use std::collections::HashMap;

pub(crate) const LINE: u32 = 16;
pub(crate) const SETS: usize = 128;
pub(crate) const WAYS: usize = 4;

/// One line that was touched through the cached mapping. Times are the model's own sequence numbers; 0 is never.
#[derive(Clone, Copy, Default)]
struct Line {
    dirty: u16,
    /// Ways of the set flushed and invalidated since the last store.
    flushed_ways: u8,
    invalidated_ways: u8,
    /// Bytes a hardware engine stored while the line was held.
    stale: u16,
    held: u64,
    invalidated: u64,
    writer_pc: u32,
    hw: (&'static str, u32),
}

/// Who stored or loaded behind the cache's back.
#[derive(Clone, Copy)]
pub(crate) struct Hw {
    pub(crate) by: &'static str,
    /// The instruction that started the engine (or made the uncached access).
    pub(crate) pc: u32,
    pub(crate) icount: u64,
}

pub(crate) struct Model {
    seq: u64,
    lines: HashMap<u32, Line>,
    set_invalidated: [[u64; WAYS]; SETS],
    /// The lines of each set with unflushed stores. Judged at each operation, so that a later flush cannot hide what an
    /// earlier invalidate lost.
    dirty: Vec<Vec<u32>>,
    recent: [[u32; WAYS]; SETS],
    pub(crate) findings: Findings,
    /// Lines with unflushed stores that an invalidate with the cache switched off threw away: the start-up code
    /// initialising the cache. Not judged: stock boot hands the whole application over like this.
    pub(crate) init_discarded: u64,
}

/// The line numbers and byte masks of `[addr, addr + len)`.
pub(crate) fn spans(addr: u32, len: u32) -> impl Iterator<Item = (u32, u16)> {
    let end = u64::from(addr) + u64::from(len);
    let lines = u64::from(addr / LINE)..end.div_ceil(u64::from(LINE));
    lines.filter(move |_| len > 0).map(move |n| {
        let base = n * u64::from(LINE);
        let lo = u64::from(addr).saturating_sub(base);
        let hi = (end - base).min(u64::from(LINE));
        (n as u32, (((1u32 << hi) - 1) & !((1u32 << lo) - 1)) as u16)
    })
}

fn set_of(line: u32) -> usize {
    line as usize % SETS
}

impl Model {
    pub(crate) fn new() -> Self {
        Self {
            seq: 0,
            lines: HashMap::new(),
            set_invalidated: [[0; WAYS]; SETS],
            dirty: vec![Vec::new(); SETS],
            recent: [[u32::MAX; WAYS]; SETS],
            findings: Findings::default(),
            init_discarded: 0,
        }
    }

    /// Would least-recently-used replacement still have the line?
    fn resident(&self, line: u32) -> bool {
        self.recent.get(set_of(line)).is_some_and(|r| r.contains(&line))
    }

    fn touch(&mut self, line: u32) {
        if let Some(r) = self.recent.get_mut(set_of(line)) {
            let at = r.iter().position(|l| *l == line).unwrap_or(WAYS - 1);
            if let Some(front) = r.get_mut(..=at) {
                front.rotate_right(1);
            }
            if let Some(first) = r.first_mut() {
                *first = line;
            }
        }
    }

    /// Applies the invalidates done since the line was last looked at; returns it.
    fn resolve(&mut self, n: u32) -> Option<Line> {
        let by_set = self.set_invalidated.get(set_of(n)).and_then(|w| w.iter().min().copied()).unwrap_or(0);
        let line = self.lines.get_mut(&n)?;
        if line.invalidated.max(by_set) > line.held {
            line.held = 0;
            line.stale = 0;
        }
        Some(*line)
    }

    fn put(&mut self, n: u32, line: Line) {
        self.lines.insert(n, line);
    }

    /// A load or store of the core through the cached mapping.
    pub(crate) fn cpu(&mut self, write: bool, addr: u32, len: u32, pc: u32, icount: u64) {
        for (n, mask) in spans(addr, len) {
            let mut line = self.resolve(n).unwrap_or_default();
            self.seq += 1;
            if line.held == 0 {
                line.held = self.seq;
            }
            if write {
                if line.dirty == 0
                    && let Some(list) = self.dirty.get_mut(set_of(n))
                {
                    list.push(n);
                }
                line.dirty |= mask;
                line.stale &= !mask;
                (line.flushed_ways, line.invalidated_ways) = (0, 0);
                line.writer_pc = pc;
            } else if line.stale & mask != 0 {
                let (by, hw_pc) = line.hw;
                let key = (Kind::StaleRead, by, 0, pc, hw_pc);
                self.findings.add(key, n * LINE, icount, self.resident(n));
            }
            self.put(n, line);
            self.touch(n);
        }
    }

    /// A load or store by a hardware engine, or through the uncached alias.
    pub(crate) fn hw(&mut self, write: bool, addr: u32, len: u32, hw: Hw) {
        for (n, mask) in spans(addr, len) {
            let Some(mut line) = self.resolve(n) else { continue };
            let resident = self.resident(n);
            if write {
                if line.dirty != 0 {
                    // the whole line is written back later, over what the engine stored
                    let key = (Kind::DirtyUnderHwWrite, hw.by, line.writer_pc, 0, hw.pc);
                    self.findings.add(key, n * LINE, hw.icount, resident);
                }
                if line.held != 0 {
                    line.stale |= mask;
                    line.hw = (hw.by, hw.pc);
                    self.put(n, line);
                }
            } else if line.dirty & mask != 0 {
                let key = (Kind::UnflushedRead, hw.by, line.writer_pc, 0, hw.pc);
                self.findings.add(key, n * LINE, hw.icount, resident);
            }
        }
    }

    /// `bg.flush_line` / `bg.invalidate_line`: one way of the set `addr` falls in.
    pub(crate) fn way(&mut self, addr: u32, way: u32, flush: bool, invalidate: bool, pc: u32, enabled: bool) {
        self.seq += 1;
        let set = set_of(addr / LINE);
        let way = way as usize % WAYS;
        if invalidate && let Some(slot) = self.set_invalidated.get_mut(set).and_then(|s| s.get_mut(way)) {
            *slot = self.seq;
        }
        let bit = 1u8 << way;
        let every = (1u8 << WAYS) - 1;
        let Self { dirty, lines, findings, recent, init_discarded, .. } = self;
        let Some(list) = dirty.get_mut(set) else { return };
        list.retain(|&n| {
            let Some(line) = lines.get_mut(&n) else { return false };
            if flush {
                line.flushed_ways |= bit;
                if line.flushed_ways == every {
                    line.dirty = 0;
                }
            }
            if invalidate && line.dirty != 0 {
                line.invalidated_ways |= bit;
                if line.invalidated_ways == every {
                    line.dirty = 0;
                    if enabled {
                        let resident = recent.get(set).is_some_and(|r| r.contains(&n));
                        let key = (Kind::DirtyDiscarded, "invalidate", line.writer_pc, 0, pc);
                        findings.add(key, n * LINE, 0, resident);
                    } else {
                        *init_discarded += 1;
                    }
                }
            }
            line.dirty != 0
        });
    }

    /// `bg.flush` / `bg.invalidate` / `bg.flush_invalidate`: the line holding `addr`.
    pub(crate) fn address(&mut self, addr: u32, flush: bool, invalidate: bool, pc: u32, enabled: bool) {
        let n = addr / LINE;
        let resident = self.resident(n);
        let Some(mut line) = self.resolve(n) else { return };
        self.seq += 1;
        if line.dirty != 0 && (flush || invalidate) {
            if !flush && !enabled {
                self.init_discarded += 1;
            } else if !flush {
                let key = (Kind::DirtyDiscarded, "invalidate", line.writer_pc, 0, pc);
                self.findings.add(key, n * LINE, 0, resident);
            }
            line.dirty = 0;
            if let Some(list) = self.dirty.get_mut(set_of(n)) {
                list.retain(|l| *l != n);
            }
        }
        if invalidate {
            line.invalidated = self.seq;
        }
        self.put(n, line);
    }

    /// Lines of `[lo, hi)` still dirty: what a continuous reader (display scan-out) would not see.
    pub(crate) fn scanout(&mut self, lo: u32, hi: u32) {
        let range = lo / LINE..hi.div_ceil(LINE);
        let mut inside: Vec<u32> = self.dirty.iter().flatten().copied().filter(|n| range.contains(n)).collect();
        inside.sort_unstable();
        for n in inside {
            if let Some(line) = self.lines.get(&n).copied() {
                let key = (Kind::DirtyInScanout, "scanout", line.writer_pc, 0, 0);
                self.findings.add(key, n * LINE, 0, self.resident(n));
            }
        }
    }

    /// The memory was replaced (a snapshot was restored): nothing is in the cache.
    pub(crate) fn clear(&mut self) {
        self.lines.clear();
        self.dirty.iter_mut().for_each(Vec::clear);
    }
}
