//! The result of a scenario run, as the stable text (`key value` lines) or one JSON object.

use super::explain;
use super::observe::{HdmiRecord, PortRecord};
use serde_json::{Value, json};
use std::collections::BTreeMap;

/// Why the run ended before its ticks were up.
pub struct StopInfo {
    pub message: String,
    /// The unlisted register of a strict stop.
    pub addr: Option<u32>,
    /// Spec entries of that register (`explain`).
    pub spec: Vec<Value>,
}

/// Served bytes of one spec register.
pub struct Group {
    pub register: String,
    pub row: String,
    pub tag: String,
    pub status: String,
    pub bytes: u32,
    pub reads: u64,
    pub writes: u64,
}

/// Everything a run found.
pub struct Report {
    pub spec_version: String,
    pub requested: Vec<String>,
    pub rows: Vec<String>,
    pub ignored: Vec<String>,
    pub mode: &'static str,
    pub rx: u32,
    pub source: Option<u8>,
    pub ticks_requested: u32,
    pub ticks_run: u32,
    pub stop: Option<StopInfo>,
    pub ui: Vec<(u32, u8)>,
    pub ports: Vec<PortRecord>,
    pub hdmi: Vec<HdmiRecord>,
    pub used: BTreeMap<u32, (bool, bool)>,
    pub unlisted: Vec<(u32, bool, bool)>,
    pub groups: Vec<Group>,
    pub never_read: usize,
    pub pc: u32,
    pub icount: u64,
    pub digest: String,
}

impl Report {
    /// No stop and no register outside the table and the bytes the scenario owns.
    pub fn strict_clean(&self) -> bool {
        self.stop.is_none() && self.unlisted.is_empty()
    }

    fn used_counts(&self) -> (usize, usize, usize) {
        let read_only = self.used.values().filter(|(r, w)| *r && !*w).count();
        let write_only = self.used.values().filter(|(r, w)| !*r && *w).count();
        (read_only, write_only, self.used.len() - read_only - write_only)
    }

    fn served_totals(&self) -> (u32, u64, u64, u32) {
        let listed: u32 = self.groups.iter().filter(|g| g.status == "listed-latch").map(|g| g.bytes).sum();
        (
            self.groups.iter().map(|g| g.bytes).sum(),
            self.groups.iter().map(|g| g.reads).sum(),
            self.groups.iter().map(|g| g.writes).sum(),
            listed,
        )
    }

    /// The JSON object of `--json`.
    pub fn json(&self) -> Value {
        let (ro, wo, rw) = self.used_counts();
        let (bytes, reads, writes, listed) = self.served_totals();
        let stop = self.stop.as_ref().map(|s| json!({"message": s.message, "addr": s.addr, "spec": s.spec}));
        json!({
            "spec_version": self.spec_version, "requested": self.requested, "rows": self.rows,
            "mode": self.mode, "rx": self.rx, "source": self.source,
            "ticks_requested": self.ticks_requested, "ticks_run": self.ticks_run,
            "ended": if self.stop.is_some() { "stopped" } else { "time" }, "stop": stop,
            "ui": self.ui.iter().map(|(t, s)| json!({"tick": t, "state": s})).collect::<Vec<_>>(),
            "ports": self.ports.iter().map(PortRecord::json).collect::<Vec<_>>(),
            "hdmi": self.hdmi.iter().map(HdmiRecord::json).collect::<Vec<_>>(),
            "registers_used": {"total": self.used.len(), "read_only": ro, "write_only": wo, "read_write": rw},
            "unlisted": self.unlisted.iter().map(|(a, r, w)| json!({"addr": a, "read": r, "write": w})).collect::<Vec<_>>(),
            "served": {"bytes": bytes, "reads": reads, "writes": writes, "listed_latch_bytes": listed,
                       "never_read": self.never_read,
                       "registers": self.groups.iter().map(|g| json!({"register": g.register, "row": g.row,
                           "tag": g.tag, "status": g.status, "bytes": g.bytes, "reads": g.reads,
                           "writes": g.writes})).collect::<Vec<_>>()},
            "ignored": self.ignored, "strict_clean": self.strict_clean(),
            "pc": self.pc, "icount": self.icount, "digest": self.digest,
        })
    }

    /// The text of the default output: `key value` lines in a fixed order. `log` adds the per-register table.
    pub fn text(&self, log: bool) -> Vec<String> {
        let (ro, wo, rw) = self.used_counts();
        let (bytes, reads, writes, listed) = self.served_totals();
        let mut out = vec![
            format!("spec_version {}", self.spec_version),
            format!("rows {}", self.rows.join(" ")),
            format!("mode {}", self.mode),
            format!("rx {}", self.rx),
            format!("source {}", self.source.map_or("-".to_owned(), |s| s.to_string())),
            format!("ticks_requested {}", self.ticks_requested),
            format!("ticks_run {}", self.ticks_run),
        ];
        match &self.stop {
            None => out.push("ended time".to_owned()),
            Some(s) => {
                out.push(format!("ended stopped {}", s.message));
                out.push(format!("stop_addr {}", s.addr.map_or("-".to_owned(), |a| format!("{a:#010x}"))));
                if s.spec.is_empty() {
                    out.push("stop_spec none".to_owned());
                }
                for line in explain::lines(&s.spec) {
                    out.push(format!("stop_spec {line}"));
                }
            }
        }
        out.extend(self.ui.iter().map(|(t, s)| format!("ui tick={t} state={s:#04x}")));
        out.extend(self.ports.iter().map(PortRecord::text));
        out.extend(self.hdmi.iter().map(HdmiRecord::text));
        out.push(format!("registers_used total={} read_only={ro} write_only={wo} read_write={rw}", self.used.len()));
        out.push(format!("unlisted count={}", self.unlisted.len()));
        out.extend(self.unlisted.iter().map(|(a, r, w)| format!("unlisted {a:#010x} read={r} write={w}")));
        out.push(format!(
            "served bytes={bytes} reads={reads} writes={writes} listed_latch_bytes={listed} never_read={}",
            self.never_read
        ));
        if log {
            out.extend(self.groups.iter().map(|g| {
                format!(
                    "served_register {} row={} tag={} status={} bytes={} reads={} writes={}",
                    g.register, g.row, g.tag, g.status, g.bytes, g.reads, g.writes
                )
            }));
        }
        out.extend(self.ignored.iter().map(|i| format!("ignored {i}")));
        out.push(format!("strict_clean {}", if self.strict_clean() { "yes" } else { "no" }));
        out.push(format!("pc {:#010x}", self.pc));
        out.push(format!("icount {}", self.icount));
        out.push(format!("digest {}", self.digest));
        out
    }
}
