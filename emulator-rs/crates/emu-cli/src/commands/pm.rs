//! `emu pm`: the five PM 8051 scenarios and the stub run, in the shape of `export_pm.py`. Offline, emulator only.

use crate::cli::PmArgs;
use crate::errors::usage;
use crate::exec::stop_plain;
use emu_i8051::pm::{Pm, Seen};
use emu_i8051::pm_scenarios::{BUTTONS, Windows, power_wake_on, running_main_cpu_on, standby_request_on};
use emu_i8051::{AccessLog, stub};
use serde_json::{Value, json};

/// The windows of `export_pm.py`.
const SHORT: Windows = Windows {
    boot: 3_000_000,
    idle: 1_000_000,
    held: 2_000_000,
    to_wait: 1_000_000,
    waiting: 300_000,
    woken: 3_000_000,
};
const NAMES: [&str; 6] = ["power", "ladder 0", "ladder 1", "standby", "wake", "stub"];

/// Runs the command.
pub fn run(a: &PmArgs) -> anyhow::Result<u8> {
    if let Some(bad) = a.only.iter().find(|n| !NAMES.contains(&n.as_str())) {
        return Err(usage(format!("unknown scenario {bad:?}; one of {}", NAMES.join(", "))));
    }
    let flash = emu_core::dump::read_holed(std::path::Path::new(&a.flash))?;
    let w = if a.short { SHORT } else { Windows::default() };
    let wanted = |n: &str| a.only.is_empty() || a.only.iter().any(|o| o == n);
    let log = AccessLog::default();
    let start = || -> anyhow::Result<Pm> {
        let mut pm = Pm::new(&flash).map_err(stop_plain)?;
        if a.census.is_some() {
            pm.core.set_access_log(log.clone());
        }
        Ok(pm)
    };
    let mut seen = Vec::new();
    for b in BUTTONS.into_iter().filter(|b| wanted(b)) {
        seen.push(running_main_cpu_on(&mut start()?, b, w).map_err(stop_plain)?);
    }
    if wanted("standby") {
        seen.push(standby_request_on(&mut start()?, w).map_err(stop_plain)?);
    }
    if wanted("wake") {
        seen.push(power_wake_on(&mut start()?, w).map_err(stop_plain)?);
    }
    if let Some(path) = &a.census {
        std::fs::write(path, log.to_json()).map_err(|e| usage(format!("cannot write {}: {e}", path.display())))?;
    }
    let stub = if wanted("stub") { Some(stub_value(&flash)?) } else { None };
    if a.json {
        let windows = json!({"boot": w.boot, "idle": w.idle, "held": w.held, "to_wait": w.to_wait, "waiting": w.waiting, "woken": w.woken});
        let seen: Vec<Value> = seen.iter().map(seen_value).collect();
        println!("{}", json!({"windows": windows, "seen": seen, "stub": stub}));
    } else {
        println!(
            "{:<44} {:>11} {:>5} {:>5} {:>6} {:>5} {:>5}",
            "scenario", "instr", "pstat", "wake", "writes", "hb", "wd"
        );
        for s in &seen {
            println!(
                "{:<44} {:>11} {:>5} {:>5} {:>6} {:>5} {:>5}",
                s.name,
                s.instructions,
                s.power_state,
                s.wake_cause,
                s.new_writes.len(),
                s.heartbeat_read,
                s.watchdog_written
            );
        }
        if let Some(s) = stub {
            println!("stub: {s}");
        }
    }
    Ok(0)
}

fn seen_value(s: &Seen) -> Value {
    json!({
        "name": s.name, "instructions": s.instructions, "key_bytes": s.key_bytes,
        "new_writes": s.new_writes.iter().map(|(a, v)| json!([a, v])).collect::<Vec<_>>(),
        "power_state": s.power_state, "wake_cause": s.wake_cause,
        "heartbeat_read": s.heartbeat_read, "watchdog_written": s.watchdog_written,
    })
}

/// `mcu8051_stub.json` of `export_pm.py`: counts and the position-weighted checksum of the written values.
fn stub_value(flash: &[u8]) -> anyhow::Result<Value> {
    let run = stub::run(flash, 1000).map_err(stop_plain)?;
    let all = run
        .xdata_writes
        .iter()
        .map(|(a, v)| (u32::from(*a), u32::from(*v)))
        .chain(run.direct_writes.iter().map(|(a, v)| (u32::from(*a), u32::from(*v))));
    let mut total = 0u32;
    for (n, (a, v)) in all.enumerate() {
        total = total.wrapping_add((a * 257 + v).wrapping_mul(n as u32 + 1));
    }
    Ok(json!({"steps": run.steps, "parked_at": run.parked_at, "xdata_writes": run.xdata_writes.len(),
        "direct_writes": run.direct_writes.len(), "checksum": total}))
}
