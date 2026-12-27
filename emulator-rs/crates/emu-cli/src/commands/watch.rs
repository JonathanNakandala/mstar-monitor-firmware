//! `emu watch`: run with memory or register watches and list the accesses that matched.
//!
//! A watch is `START[+LEN][:KINDS][:ACTION]`: `0xA0000840`, `0x02000000+0x100:w`, `0xA0000840:rw:stop`. `KINDS` is
//! `r`, `w` or `rw` (default `rw`), `ACTION` is `log` (default) or `stop` (the run ends at the end of the block that
//! holds the access). `pc` and `icount` of a hit are those of the start of the block (the Python `cpu.pc` while a block
//! runs); stores are recorded before they are attempted.

use crate::cli::{Image, Target};
use crate::errors::usage;
use crate::exec::{has_target, run_target, stop};
use crate::load;
use clap::Args;
use emu_machine::{Machine, WATCH_READ, WATCH_WRITE, WatchAction, WatchHit};
use serde_json::{Value, json};

/// `emu watch`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct WatchArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Stop condition.
    #[command(flatten)]
    pub target: Target,
    /// What to watch, `START[+LEN][:r|w|rw][:log|stop]` (repeatable), such as `0x02000000+0x100:w`. Default: one
    /// byte, reads and writes, log.
    #[arg(long = "watch", required = true)]
    pub watches: Vec<String>,
    /// List at most this many accesses. The rest are only counted.
    #[arg(long, default_value_t = 100_000)]
    pub max_hits: usize,
    /// Print one JSON object instead of text.
    #[arg(long)]
    pub json: bool,
}

fn number(text: &str) -> anyhow::Result<u32> {
    let t = text.trim().replace('_', "");
    let parsed = match t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        Some(hex) => u32::from_str_radix(hex, 16),
        None => t.parse(),
    };
    parsed.map_err(|e| usage(format!("{text:?} is not a 32-bit number: {e}")))
}

/// Parses one `--watch` value into `(start, len, kinds, action)`.
pub fn parse_watch(spec: &str) -> anyhow::Result<(u32, u32, u8, WatchAction)> {
    let mut parts = spec.split(':');
    let range = parts.next().unwrap_or_default();
    let (start, len) = match range.split_once('+') {
        Some((s, l)) => (number(s)?, number(l)?),
        None => (number(range)?, 1),
    };
    let (mut kinds, mut action) = (WATCH_READ | WATCH_WRITE, WatchAction::Log);
    for part in parts {
        match part {
            "r" => kinds = WATCH_READ,
            "w" => kinds = WATCH_WRITE,
            "rw" | "wr" => kinds = WATCH_READ | WATCH_WRITE,
            "log" => action = WatchAction::Log,
            "stop" => action = WatchAction::Stop,
            other => return Err(usage(format!("watch {spec:?}: unknown part {other:?} (r, w, rw, log, stop)"))),
        }
    }
    if len == 0 {
        return Err(usage(format!("watch {spec:?}: the length is 0")));
    }
    Ok((start, len, kinds, action))
}

fn hit_json(h: &WatchHit) -> Value {
    json!({
        "seq": h.seq, "watch": h.id, "pc": h.pc, "icount": h.icount, "addr": h.addr, "size": h.size,
        "kind": if h.write { "w" } else { "r" }, "value": h.value, "stop": h.stop,
    })
}

fn hit_line(h: &WatchHit) -> String {
    let value = h.value.map_or("refused".to_owned(), |v| format!("{v:#x}"));
    format!(
        "#{:<5} watch {} {} {:#010x} size {} value {value}  block pc {:#010x} icount {}{}",
        h.seq,
        h.id,
        if h.write { "w" } else { "r" },
        h.addr,
        h.size,
        h.pc,
        h.icount,
        if h.stop { "  STOP" } else { "" }
    )
}

/// Installs the watches of `specs` on `m`.
pub fn install(m: &mut Machine, specs: &[String], cap: usize) -> anyhow::Result<()> {
    m.set_watch_cap(cap);
    for spec in specs {
        let (start, len, kinds, action) = parse_watch(spec)?;
        m.add_watch(start, len, kinds, action).map_err(|e| usage(format!("watch {spec:?}: {e}")))?;
    }
    Ok(())
}

/// Runs the command.
pub fn run(a: &WatchArgs) -> anyhow::Result<u8> {
    if !has_target(&a.target) {
        return Err(usage("emu watch needs one of --steps N, --until-pc ADDR, --ticks N"));
    }
    let mut m = load::machine(&a.image)?;
    install(&mut m, &a.watches, a.max_hits)?;
    let ran = run_target(&mut m, &a.target);
    let stopped = m.watch_stop();
    if a.json {
        let hits: Vec<Value> = m.watch_hits().iter().map(hit_json).collect();
        let out = json!({
            "pc": m.cpu.pc, "icount": m.cpu.icount, "total_hits": m.watch_hit_count(), "hits": hits,
            "stopped_by": stopped.as_ref().map(hit_json),
            "error": ran.as_ref().err().map(ToString::to_string),
        });
        println!("{out}");
    } else {
        m.watch_hits().iter().for_each(|h| println!("{}", hit_line(h)));
        println!(
            "{} hits ({} kept)  pc {:#010x}  icount {}{}",
            m.watch_hit_count(),
            m.watch_hits().len(),
            m.cpu.pc,
            m.cpu.icount,
            if stopped.is_some() { "  (stopped by a watch)" } else { "" }
        );
    }
    match ran {
        Ok(_) => Ok(0),
        // A run that ran into an emulator error still reported its hits; the exit code says it failed.
        Err(e) if e.downcast_ref::<crate::errors::Stop>().is_some() => Err(e),
        Err(e) => Err(stop(&m, emu_core::EmuError::InvalidArgument(e.to_string()))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn specs_parse() {
        assert_eq!(parse_watch("0x10").unwrap(), (0x10, 1, 3, WatchAction::Log));
        assert_eq!(parse_watch("0xA0000840+4:w:stop").unwrap(), (0xA000_0840, 4, 2, WatchAction::Stop));
        assert_eq!(parse_watch("16+0x10:r").unwrap(), (16, 16, 1, WatchAction::Log));
        assert!(parse_watch("0x10+0").is_err() && parse_watch("zz").is_err() && parse_watch("1:x").is_err());
    }
}
