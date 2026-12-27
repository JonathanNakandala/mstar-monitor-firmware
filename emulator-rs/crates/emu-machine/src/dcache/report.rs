//! Findings, grouped by (kind, engine, instruction), and the `emu.dcache/1` document.

use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fmt::Write as _;

/// Most distinct findings kept; further ones are counted only.
const CAP: usize = 1_000;

/// What is wrong.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    /// An engine (or an uncached load) read bytes the core had stored and not flushed.
    UnflushedRead,
    /// The core loaded bytes an engine had stored since the line was brought in, with no invalidate between.
    StaleRead,
    /// An engine stored into a line with unflushed core stores: a later write-back overwrites the engine's data.
    DirtyUnderHwWrite,
    /// A line with unflushed stores was invalidated: the stores are lost.
    DirtyDiscarded,
    /// Unflushed stores inside a range declared as read continuously (display scan-out).
    DirtyInScanout,
}

impl Kind {
    /// The name used in the report.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::UnflushedRead => "unflushed_read",
            Self::StaleRead => "stale_read",
            Self::DirtyUnderHwWrite => "dirty_under_hw_write",
            Self::DirtyDiscarded => "dirty_discarded",
            Self::DirtyInScanout => "dirty_in_scanout",
        }
    }
}

/// Kind, engine, the pc that stored, the pc that loaded, the pc that started the engine (0: not applicable).
pub(crate) type Key = (Kind, &'static str, u32, u32, u32);

/// One group.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Finding {
    /// What is wrong.
    pub kind: Kind,
    /// The engine: `bdma`, `ge`, `ldm-dma`, `cpu-uncached`, `invalidate`, `scanout`.
    pub by: &'static str,
    /// The instruction that made the cached store (the last one of the line).
    pub writer_pc: u32,
    /// The instruction that loaded stale bytes.
    pub reader_pc: u32,
    /// The instruction that started the engine, made the uncached access or invalidated the line.
    pub trigger_pc: u32,
    /// How many times a line was caught.
    pub count: u64,
    /// Of those, lines that least-recently-used replacement would still have held (hardware most likely fails too).
    pub resident: u64,
    /// Lowest and highest line address.
    pub lines: (u32, u32),
    /// Instructions run at the first catch (0: found at the report).
    pub first_icount: u64,
}

impl Finding {
    /// True if an instruction of the finding lies in one of the ranges.
    #[must_use]
    pub fn touches(&self, ranges: &[(u32, u32)]) -> bool {
        [self.writer_pc, self.reader_pc, self.trigger_pc]
            .iter()
            .any(|pc| ranges.iter().any(|(lo, hi)| (*lo..*hi).contains(pc)))
    }

    fn to_json(self) -> Value {
        json!({"kind": self.kind.name(), "by": self.by, "writer_pc": self.writer_pc, "reader_pc": self.reader_pc,
               "trigger_pc": self.trigger_pc, "count": self.count, "resident": self.resident,
               "first_line": self.lines.0, "last_line": self.lines.1, "first_icount": self.first_icount})
    }
}

#[derive(Clone, Default)]
pub(crate) struct Findings {
    groups: BTreeMap<Key, Finding>,
    dropped: u64,
}

impl Findings {
    pub(crate) fn add(&mut self, key: Key, line: u32, icount: u64, resident: bool) {
        if !self.groups.contains_key(&key) && self.groups.len() >= CAP {
            self.dropped += 1;
            return;
        }
        let (kind, by, writer_pc, reader_pc, trigger_pc) = key;
        let f = self.groups.entry(key).or_insert(Finding {
            kind,
            by,
            writer_pc,
            reader_pc,
            trigger_pc,
            count: 0,
            resident: 0,
            lines: (line, line),
            first_icount: icount,
        });
        f.count += 1;
        f.resident += u64::from(resident);
        f.lines = (f.lines.0.min(line), f.lines.1.max(line));
    }

    pub(crate) fn list(&self) -> Vec<Finding> {
        self.groups.values().copied().collect()
    }

    pub(crate) fn dropped(&self) -> u64 {
        self.dropped
    }
}

/// How much was there to check: per engine (reads, writes, bytes).
pub type Traffic = BTreeMap<&'static str, (u64, u64, u64)>;

/// The result.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct DcacheReport {
    /// The findings.
    pub findings: Vec<Finding>,
    /// Distinct findings beyond the cap.
    pub dropped: u64,
    /// Engine accesses seen. A quiet report with nothing here checked nothing.
    pub traffic: Traffic,
    /// Cached loads and stores of DRAM seen.
    pub cpu_accesses: (u64, u64),
    /// Cache instructions by name.
    pub cache_ops: BTreeMap<&'static str, u64>,
    /// Lines with unflushed stores thrown away by an invalidate while the cache was switched off (not findings).
    pub discarded_by_cache_init: u64,
}

const LIMITS: [&str; 7] = [
    "write-back is assumed, not shown: stock boot never flushes the application it hands over, which a write-back \
     cache would have to lose; if the cache writes through, only stale_read is a real hazard",
    "no eviction: a finding with resident 0 may work on hardware by chance; `resident` assumes LRU, which is unproven",
    "engines seen: BDMA, the 2D engine and LDM-DMA when attached, plus the uncached alias; scan-out only for declared ranges",
    "not seen: the display, scaler and other masters, hooks' loads and stores, emulator pokes, the I-cache",
    "write-buffer ordering (syncwritebuffer) is not checked",
    "geometry (8 KiB, 4 ways, 16-byte lines, write-back, write-allocate) is read from the flush routine, not measured",
    "only paths the run executed",
];

impl DcacheReport {
    /// The `emu.dcache/1` document.
    #[must_use]
    pub fn to_json(&self) -> Value {
        let traffic: BTreeMap<&str, Value> =
            self.traffic.iter().map(|(k, (r, w, b))| (*k, json!({"reads": r, "writes": w, "bytes": b}))).collect();
        json!({"schema": "emu.dcache/1", "findings": self.findings.iter().map(|f| f.to_json()).collect::<Vec<_>>(),
               "dropped": self.dropped, "hw_traffic": traffic,
               "cpu_loads": self.cpu_accesses.0, "cpu_stores": self.cpu_accesses.1,
               "cache_ops": self.cache_ops, "discarded_by_cache_init": self.discarded_by_cache_init,
               "limits": LIMITS})
    }

    /// The report as text.
    #[must_use]
    pub fn text(&self) -> String {
        let mut out = format!(
            "dcache: {} findings ({} dropped), {} cached loads, {} cached stores\n",
            self.findings.len(),
            self.dropped,
            self.cpu_accesses.0,
            self.cpu_accesses.1
        );
        if self.discarded_by_cache_init > 0 {
            let n = self.discarded_by_cache_init;
            let _ = writeln!(out, "  not judged: {n} unflushed lines dropped by the start-up code with the cache off");
        }
        for (by, (r, w, b)) in &self.traffic {
            let _ = writeln!(out, "  engine {by}: {r} reads, {w} writes, {b} bytes");
        }
        for (op, n) in &self.cache_ops {
            let _ = writeln!(out, "  cache op {op}: {n}");
        }
        for f in &self.findings {
            let _ = write!(
                out,
                "  {} by {}: {} lines caught ({} resident) {:#x}..{:#x}",
                f.kind.name(),
                f.by,
                f.count,
                f.resident,
                f.lines.0,
                f.lines.1
            );
            for (what, pc) in [("stored", f.writer_pc), ("loaded", f.reader_pc), ("triggered", f.trigger_pc)] {
                if pc != 0 {
                    let _ = write!(out, ", {what} at {pc:#x}");
                }
            }
            out.push('\n');
        }
        out
    }
}
