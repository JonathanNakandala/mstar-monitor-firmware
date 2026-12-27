//! PM-visible GPIO and hub-control line states per boot-failure class, from the emulator.
//!
//! Read-only observation only: store watches (`WatchAction::Log`) on GPIO 0x42c (latch) and 0x42e (enable), the register
//! log for reads of 0x424 (detect), and the PM 8051 model's write log. Nothing here changes behaviour. The USB5734 hub is
//! not a modelled device, so "hub state" is the documented meaning of the pins [I].
//! Damaged images are in-memory copies of the dump; only hashes and offsets are reported.
//!
//! `cargo test --release -p emu-machine --test hub_states -- --ignored` runs every class; with `DEC02T1_OUT=<path>`
//! the table is written there.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::format_collect)]

#[path = "hub_states/assess.rs"]
mod assess;
#[path = "hub_states/classes.rs"]
mod classes;
mod common;

use assess::{assess, meta};
use classes::{CLASSES, Class, apply, ranges};
use common::stock_image;
use emu_bus::StrictTable;
use emu_core::{Addr, EmuError, Width};
use emu_i8051::pm::{BOOT, Pm};
use emu_i8051::stub;
use emu_machine::{BOOT_LIMIT, MAIN_LOOP, Machine, Session, WATCH_WRITE, WatchAction, registers_path};
use emu_testkit::{repo_file, skip_unless};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

const LATCH: u32 = 0xA000_0858; // register 0x42c
const ENABLE: u32 = 0xA000_085C; // register 0x42e
const DETECT: u32 = 0xA000_0848; // register 0x424
const SETTLE_TICKS: u32 = 2000;
const KEEP: usize = 64;

fn sha(data: &[u8]) -> String {
    Sha256::digest(data).iter().map(|b| format!("{b:02x}")).collect()
}

fn reg(m: &mut Machine, addr: u32) -> Value {
    m.map.read(Addr::new(addr), Width::Byte).map_or(Value::Null, |v| json!(v & 0xFF))
}

/// What the latch bits mean when the firmware drives them (all [I]).
fn lines(latch: u64) -> Value {
    let bit = |n: u32| (latch >> n) & 1;
    json!({
        "latch": latch,
        "bits_5_2_hub_power": if bit(5) == 1 && bit(2) == 1 { "on" } else if bit(5) == 0 && bit(2) == 0 { "off" } else { "mixed" },
        "bit_7_reset_or_vbus": if bit(7) == 1 { "high" } else { "low" },
        "bit_4_upstream_enable_active_low": if bit(4) == 0 { "enabled" } else { "disabled" },
        "bit_1_upstream_select": bit(1),
    })
}

fn run_ap(image: &[u8]) -> Value {
    let table = StrictTable::load_file(&registers_path().unwrap()).unwrap();
    let mut m = Machine::with_table(image, table, false).unwrap();
    let default_latch = reg(&mut m, LATCH);
    let default_enable = reg(&mut m, ENABLE);
    m.add_watch(LATCH, 1, WATCH_WRITE, WatchAction::Log).unwrap();
    m.add_watch(ENABLE, 1, WATCH_WRITE, WatchAction::Log).unwrap();
    m.set_register_log(true);
    let mut settle = Value::Null;
    let (verdict, error) = match m.run_until(&[MAIN_LOOP], BOOT_LIMIT) {
        Ok(_) => {
            settle = match Session::attach(&mut m, true).and_then(|mut s| s.run(&mut m, SETTLE_TICKS)) {
                Ok(end) => json!(format!("{end:?}")),
                Err(e) => json!(format!("error: {}", error_kind(&e))),
            };
            ("main-loop", Value::Null)
        }
        Err(EmuError::CrcLoop(s)) => ("crc-loop", json!(s)),
        Err(EmuError::Stuck(s)) if s.starts_with("FirmwareAssert") => ("assert", json!(s)),
        Err(e) => ("emulator-stop", json!(error_kind(&e))),
    };
    let hits: Vec<Value> = m
        .watch_hits()
        .iter()
        .map(|h| json!({"icount": h.icount, "pc": h.pc, "reg": if h.addr == LATCH { "0x42c" } else { "0x42e" }, "value": h.value.unwrap_or(0) & 0xFF}))
        .collect();
    let count = |reg: &str| hits.iter().filter(|h| h["reg"] == reg).count();
    let (latch_writes, enable_writes) = (count("0x42c"), count("0x42e"));
    let detect_reads = m.register_log().get(&DETECT).map_or(0, |u| u.reads);
    let (latch, enable) = (reg(&mut m, LATCH), reg(&mut m, ENABLE));
    let pulse = {
        let v: Vec<u64> = hits.iter().filter(|h| h["reg"] == "0x42c").map(|h| h["value"].as_u64().unwrap()).collect();
        v.windows(2).any(|w| w[0] & 0x80 == 0 && w[1] & 0x80 != 0) && v.iter().any(|x| x & 0x80 == 0)
    };
    let driven = latch_writes + enable_writes > 0;
    json!({
        "verdict": verdict, "error": error, "phase": m.phase().name(), "instructions": m.cpu.icount,
        "settle_session": settle,
        "gpio": {
            "model_default_before_boot": {"latch": default_latch, "enable": default_enable},
            "latch_write_count": latch_writes, "enable_write_count": enable_writes,
            "detect_read_count": detect_reads, "reset_pulse_on_bit_7_seen": pulse,
            "first_write_icount": hits.first().map(|h| h["icount"].clone()),
            "writes_first": hits.iter().take(KEEP).collect::<Vec<_>>(),
            "final": {"latch": latch, "enable": enable},
        },
        "hub_control_lines": if driven { lines(latch.as_u64().unwrap_or(0)) } else { Value::Null },
        "driven_by_ap": driven,
    })
}

fn error_kind(e: &EmuError) -> String {
    format!("{e}").chars().take(80).collect()
}

/// The PM model with what the 8051 stub leaves behind: every PM pin an input (0x42e = 0xFF) [C, `stub::run`].
fn fresh_pm(image: &[u8]) -> Option<Pm> {
    let mut pm = Pm::new(image).ok()?;
    pm.poke(0x42E, 0xFF).ok()?;
    Some(pm)
}

fn run_pm(image: &[u8]) -> Value {
    let stub = stub::run(image, 10_000).map_or_else(
        |e| json!({"error": error_kind(&e)}),
        |s| json!({"steps": s.steps, "xdata_writes": s.xdata_writes.iter().map(|(a, v)| json!([a, v])).collect::<Vec<_>>()}),
    );
    let Some(mut pm) = fresh_pm(image) else { return json!({"stub": stub, "boot": {"error": "no PM model"}}) };
    let ended = pm.boot(BOOT).err().map(|e| error_kind(&e));
    let gpio: Vec<Value> =
        pm.writes().into_iter().filter(|(a, _)| matches!(*a, 0x42C | 0x42E)).map(|(a, v)| json!([a, v])).collect();
    let first = if gpio.is_empty() { json!([]) } else { gpio_changes(image) };
    let mut peek = |a: u16| pm.peek(a).map_or(Value::Null, |v| json!(v));
    json!({"stub": stub, "gpio_register_changes": first, "boot": {
        "instructions": BOOT, "stopped_with": ended, "gpio_writes_outside_interrupts": gpio,
        "power_mode_5535": peek(0x5535), "sub_state_5536": peek(0x5536), "latch_0x42c": peek(0x42C), "enable_0x42e": peek(0x42E),
    }})
}

/// Every PM instruction that changes 0x42e or 0x42c during the boot (single-stepped re-run of the same boot; the pc is
/// withheld inside the PM code range the repository policy keeps closed).
fn gpio_changes(image: &[u8]) -> Value {
    const CLOSED: std::ops::RangeInclusive<u16> = 0x2520..=0x264F;
    let Some(mut pm) = fresh_pm(image) else { return Value::Null };
    let mut before = [0x42E, 0x42C].map(|a| pm.peek(a).unwrap_or(0));
    let mut out = Vec::new();
    for _ in 0..BOOT {
        let pc = pm.core.pc;
        if pm.core.step().is_err() {
            break;
        }
        let now = [0x42E, 0x42C].map(|a| pm.peek(a).unwrap_or(0));
        for (i, name) in ["0x42e", "0x42c"].iter().enumerate() {
            if now[i] != before[i] {
                let closed = CLOSED.contains(&pc);
                let pc = if closed { Value::Null } else { json!(pc) };
                out.push(json!({"icount": pm.core.icount, "reg": name, "from": before[i], "to": now[i], "pc": pc, "pc_withheld": closed, "in_interrupt": pm.core.in_service}));
            }
        }
        before = now;
    }
    json!(out)
}

fn one(stock: &[u8], class: &Class, ap: bool) -> Value {
    let image = apply(stock, class);
    let pm = run_pm(&image);
    let ap = if ap { run_ap(&image) } else { Value::Null };
    json!({
        "id": class.id, "group": class.group, "what": class.what,
        "edits": ranges(class).iter().map(|(a, b)| json!({"from": a, "to": b})).collect::<Vec<_>>(),
        "image_sha256": sha(&image), "assessment": if ap.is_null() { Value::Null } else { assess(class.group, &ap, &pm) }, "ap": ap, "pm": pm,
    })
}

#[test]
fn pm_side_gpio_writes_of_the_stock_image_are_the_stub_inputs_only() {
    let stock = skip_unless!(stock_image());
    let pm = run_pm(&stock);
    let writes = pm["stub"]["xdata_writes"].as_array().unwrap();
    assert!(writes.iter().any(|w| w == &json!([0x42E, 0xFF])), "stub sets the enable register to inputs: {writes:?}");
    assert!(pm["boot"]["gpio_writes_outside_interrupts"].as_array().is_some(), "{pm}");
    let mut seen = std::collections::BTreeSet::new();
    for c in CLASSES {
        assert!(seen.insert(c.id), "duplicate class {}", c.id);
        let image = apply(&stock, c);
        assert_eq!(image.len(), stock.len());
        assert_eq!(image == stock, c.edits.is_empty(), "{}: a damaged class must differ from the stock image", c.id);
    }
}

#[test]
#[ignore = "boots every damaged image once (about a minute in release); needs the dump"]
fn gpio_and_hub_lines_per_boot_failure_class() {
    let stock = skip_unless!(stock_image());
    let rows: Vec<Value> = CLASSES.iter().map(|c| one(&stock, c, true)).collect();
    let verdict = |id: &str| rows.iter().find(|r| r["id"] == id).unwrap()["ap"]["verdict"].clone();
    assert_eq!(verdict("stock"), "main-loop");
    for id in ["app-crc-bit-flip", "app-blank", "torn-sector-erased", "torn-sector-zero", "descriptor-crc-word"] {
        assert_eq!(verdict(id), "crc-loop", "{id}");
    }
    assert_eq!(verdict("partition-body-bit-flip"), "main-loop");
    if let Ok(out) = std::env::var("DEC02T1_OUT") {
        let image_name = "firmware-library/UP2718Q-full-1.bin";
        let file = repo_file(image_name).and_then(|p| emu_core::dump::read_holed(&p).ok()).unwrap();
        let mut doc = meta();
        doc["image"] = json!({"path": image_name, "sha256": sha(&file)});
        doc["classes"] = json!(rows);
        std::fs::write(out, serde_json::to_string_pretty(&doc).unwrap() + "\n").unwrap();
    }
}
