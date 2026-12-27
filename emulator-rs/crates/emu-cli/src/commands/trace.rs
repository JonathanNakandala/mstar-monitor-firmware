//! `emu trace`: run and write the observers' records to files: the bus trace (`bus_trace_<image>_*.jsonl` format), the
//! executed-instruction set and the register access census.
//!
//! * `--bus FILE`: one JSON object per register access (keys sorted: address, error, icount, kind, phase, seq, size,
//!   value) and a last `{"kind":"end",...}` record, as the reference emulator's `export_oracle`.
//! * `--executed FILE`: `{"image","icount","count","pairs","addresses":[...],"keys":[[address,"hex"],...]}` (the shape
//!   of the reference emulator's `export_executed`; `addresses` sorted distinct, `keys` sorted `(address, raw bytes)`).
//! * `--census FILE`: per register address `reads`, `writes`, `first_pc`, `first_icount` (the census of
//!   `touch_census.py`, with the first pc of the block of the first access).

use crate::cli::{Image, Target};
use crate::errors::usage;
use crate::exec::{has_target, run_target, stop};
use crate::load;
use clap::Args;
use emu_machine::{Machine, RunEnd};
use serde_json::{Value, json};
use std::path::{Path, PathBuf};

/// `emu trace`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only the files given with `--bus`, `--executed` and `--census`."
)]
pub struct TraceArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Stop condition.
    #[command(flatten)]
    pub target: Target,
    /// Write every register access, in order, to this file (JSON lines).
    #[arg(long)]
    pub bus: Option<PathBuf>,
    /// Keep at most this many of them. The last line says how many were dropped.
    #[arg(long, default_value_t = 2_000_000)]
    pub cap: usize,
    /// Write which instructions ran to this file (JSON).
    #[arg(long)]
    pub executed: Option<PathBuf>,
    /// Write how often each register was read and written, and from where first, to this file (JSON).
    #[arg(long)]
    pub census: Option<PathBuf>,
    /// Name of the firmware to put in the files (default: the file's name).
    #[arg(long)]
    pub label: Option<String>,
    /// Also count accesses to this range (written as for `emu watch`; repeatable).
    #[arg(long = "watch")]
    pub watches: Vec<String>,
}

fn write(path: &Path, text: &str) -> anyhow::Result<()> {
    std::fs::write(path, text).map_err(|e| usage(format!("cannot write {}: {e}", path.display())))
}

/// The bus trace file text: records, then the end record.
pub fn bus_text(m: &Machine, label: &str, ended: &str) -> String {
    let mut out = String::new();
    for t in m.bus_trace() {
        let mut rec = json!({
            "seq": t.seq, "icount": t.icount, "kind": if t.write { "w" } else { "r" }, "address": t.address,
            "size": t.size, "value": t.value, "phase": t.phase,
        });
        if let (Some(class), Some(map)) = (t.error, rec.as_object_mut()) {
            map.insert("error".into(), Value::from(class));
        }
        out.push_str(&rec.to_string());
        out.push('\n');
    }
    let end = json!({
        "kind": "end", "ended": ended, "icount": m.cpu.icount, "accesses": m.bus_trace_total(),
        "dropped": m.bus_trace_total() - m.bus_trace().len() as u64, "image": label,
    });
    out.push_str(&end.to_string());
    out.push('\n');
    out
}

/// The executed-set file text.
pub fn executed_text(m: &Machine, label: &str) -> String {
    let keys = m.executed_keys();
    let addresses = m.executed_addresses();
    let hex = |raw: u32, len: u8| format!("{raw:08x}")[..2 * usize::from(len.min(4))].to_owned();
    let pairs: Vec<Value> = keys.iter().map(|(a, raw, len)| json!([a, hex(*raw, *len)])).collect();
    json!({"image": label, "icount": m.cpu.icount, "count": addresses.len(), "pairs": keys.len(),
           "addresses": addresses, "keys": pairs})
    .to_string()
}

/// The register census file text.
pub fn registers_text(m: &Machine) -> String {
    let regs: serde_json::Map<String, Value> = m
        .register_log()
        .iter()
        .map(|(a, u)| {
            let entry =
                json!({"reads": u.reads, "writes": u.writes, "first_pc": u.first_pc, "first_icount": u.first_icount});
            (format!("{a:#x}"), entry)
        })
        .collect();
    let xc: Vec<Value> = m.xc_log().iter().map(|(a, s, w)| json!([a, s, w])).collect();
    json!({"registers": regs, "xc": xc}).to_string()
}

/// Runs the command.
pub fn run(a: &TraceArgs) -> anyhow::Result<u8> {
    if !has_target(&a.target) {
        return Err(usage("emu trace needs one of --steps N, --until-pc ADDR, --ticks N"));
    }
    if a.bus.is_none() && a.executed.is_none() && a.census.is_none() && a.watches.is_empty() {
        return Err(usage("emu trace needs --bus, --executed, --census or --watch"));
    }
    let label = a.label.clone().unwrap_or_else(|| {
        a.image.flash.file_stem().map_or_else(|| "image".to_owned(), |s| s.to_string_lossy().into_owned())
    });
    let mut m = load::machine(&a.image)?;
    if a.target.ticks.is_some() {
        // As touch_census.py: the records start at the first main-loop call (the executed set still covers the boot).
        m.main_loop().and_then(|at| m.run_until(&[at], a.target.limit)).map_err(|e| stop(&m, e))?;
    }
    if a.bus.is_some() {
        m.set_bus_trace(a.cap.max(1));
    }
    m.set_register_log(a.census.is_some());
    crate::commands::watch::install(&mut m, &a.watches, 100_000)?;
    let ran = run_target(&mut m, &a.target);
    let ended = match &ran {
        Ok(o) => match o.session {
            Some((RunEnd::Standby, _)) => "standby".to_owned(),
            Some((RunEnd::Time, _)) => "time".to_owned(),
            None if a.target.until_pc.is_some() && m.watch_stop().is_none() => "stop".to_owned(),
            None if m.watch_stop().is_some() => "watch".to_owned(),
            None => "limit".to_owned(),
        },
        Err(e) => format!("error:{e}"),
    };
    if let Some(path) = &a.bus {
        write(path, &bus_text(&m, &label, &ended))?;
    }
    if let Some(path) = &a.executed {
        write(path, &executed_text(&m, &label))?;
    }
    if let Some(path) = &a.census {
        write(path, &registers_text(&m))?;
    }
    println!(
        "ended {ended}  pc {:#010x}  icount {}  bus {} accesses  executed {} addresses  watch hits {}",
        m.cpu.pc,
        m.cpu.icount,
        m.bus_trace_total(),
        m.executed_addresses().len(),
        m.watch_hit_count()
    );
    ran.map(|_| 0)
}
