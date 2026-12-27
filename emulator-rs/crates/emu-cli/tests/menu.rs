//! `emu menu`, `emu learn` and `emu call`: usage errors, the registers.json writer and the call on a synthetic
//! image need no firmware; the menu run on the stock image is `#[ignore]`d (release:
//! `cargo test --release -p emu-cli --test menu -- --ignored`).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, emu_dell, have_registers, scratch, stdout};
use emu_testkit::{repo_file, skip_unless};
use serde_json::Value;
use std::path::PathBuf;

/// `bt.jr r9`: a function that returns at once.
const JR_R9: [u8; 2] = [0x85, 0x29];
const FUNCTION: usize = 0x2000;

/// A synthetic flash with a returning function at [`FUNCTION`] and nops everywhere else.
fn flash_with_function(name: &str) -> PathBuf {
    let dir = scratch(name);
    let mut image = vec![0u8; 0x0100_0000];
    image[FUNCTION..FUNCTION + 2].copy_from_slice(&JR_R9);
    let path = dir.join("function.bin");
    std::fs::write(&path, image).unwrap();
    path
}

fn registers_json() -> Option<PathBuf> {
    repo_file("emulator-rs/data/boards/dell-up2718q/registers.json")
}

#[test]
fn help_lists_the_new_commands() {
    let text = stdout(&emu(&["--help"]));
    for verb in ["menu", "learn", "call"] {
        assert!(text.lines().any(|l| l.trim_start().starts_with(&format!("{verb} "))), "{verb} in:\n{text}");
    }
    let menu = stdout(&emu(&["menu", "--help"]));
    assert!(menu.contains("--press") && menu.contains("--write-registers") && menu.contains("--signal-row"), "{menu}");
}

#[test]
fn signal_none_is_a_value() {
    let text = stdout(&emu(&["run", "--help"]));
    assert!(text.contains("none") && text.contains("dp4k60"), "{text}");
}

#[test]
fn an_unknown_button_is_a_usage_error() {
    let flash = common::synthetic_flash(&scratch("menu_button"));
    let o = emu(&["menu", flash.to_str().unwrap(), "--press", "menu,power"]);
    assert_eq!(code(&o), 2);
    assert!(String::from_utf8_lossy(&o.stderr).contains("unknown button"));
}

#[test]
fn an_unknown_row_is_a_usage_error() {
    if !have_registers() {
        return;
    }
    let flash = common::synthetic_flash(&scratch("menu_row"));
    let o = emu(&["learn", flash.to_str().unwrap(), "--steps", "10", "--signal-row", "no_such_row"]);
    assert_eq!(code(&o), 2, "{}", String::from_utf8_lossy(&o.stderr));
}

#[test]
fn learn_of_nothing_writes_the_empty_table() {
    if !have_registers() {
        return;
    }
    let dir = scratch("learn_empty");
    let flash = common::synthetic_flash(&dir);
    let out = dir.join("registers.json");
    let o =
        emu_dell(&["learn", flash.to_str().unwrap(), "--steps", "1000", "--write-registers", out.to_str().unwrap()]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    assert_eq!(std::fs::read_to_string(out).unwrap(), "{\n\n}\n");
}

#[test]
fn the_writer_reproduces_the_committed_registers_json_byte_for_byte() {
    let table = skip_unless!(registers_json());
    let dir = scratch("learn_roundtrip");
    let flash = common::synthetic_flash(&dir);
    let out = dir.join("registers.json");
    let o = emu_dell(&[
        "learn",
        flash.to_str().unwrap(),
        "--registers",
        table.to_str().unwrap(),
        "--steps",
        "1000",
        "--write-registers",
        out.to_str().unwrap(),
    ]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    assert!(
        emu_core::dump::read(&out).unwrap() == emu_core::dump::read(&table).unwrap(),
        "same bytes as the committed table"
    );
}

#[test]
fn call_returns_from_a_function_and_reports_the_registers() {
    if !have_registers() {
        return;
    }
    let flash = flash_with_function("call_ok");
    let flash = flash.to_str().unwrap();
    let o = emu_dell(&["call", flash, "0x2000", "--at", "reset", "--args", "5,0x10", "--json"]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    let v: Value = serde_json::from_str(stdout(&o).trim()).unwrap();
    assert_eq!((v["returned"].clone(), v["pc"].clone()), (true.into(), 0x0FFF_FFE0u32.into()));
    assert_eq!((v["r3"].clone(), v["args"].clone()), (5.into(), serde_json::json!([5, 16])));
    let text = stdout(&emu_dell(&["call", flash, "0x2000", "--at", "reset"]));
    assert!(text.starts_with("returned r11 "), "{text}");
}

#[test]
fn call_that_does_not_return_exits_1_and_a_stop_address_ends_it() {
    if !have_registers() {
        return;
    }
    let flash = flash_with_function("call_stuck");
    let flash = flash.to_str().unwrap();
    let o = emu_dell(&["call", flash, "0x4000", "--at", "reset", "--limit", "500"]);
    assert_eq!(code(&o), 1, "{}", String::from_utf8_lossy(&o.stderr));
    let o = emu_dell(&["call", flash, "0x4000", "--at", "reset", "--stop", "0x40c0"]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    assert!(stdout(&o).starts_with("stopped at 0x000040c0"), "{}", stdout(&o));
}

#[test]
fn call_usage_errors() {
    let flash = flash_with_function("call_usage");
    let flash = flash.to_str().unwrap();
    assert_eq!(code(&emu(&["call", flash, "0x2000", "--at", "reset", "--settle", "10"])), 2);
    assert_eq!(code(&emu(&["call", flash, "0x2000", "--at", "reset", "--args", "1,2,3,4,5,6,7"])), 2);
    assert_eq!(code(&emu(&["call", flash, "zz"])), 2);
}

/// The registers.json lines: `  "0x........": {"access":..,"phase":..,"assumed_zero":..}` in ascending address order.
fn check_table_format(text: &str) -> usize {
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!((lines.first(), lines.last()), (Some(&"{"), Some(&"}")));
    let mut last = 0u32;
    let entries = &lines[1..lines.len() - 1];
    for (i, line) in entries.iter().enumerate() {
        let body = line.trim_end_matches(',');
        assert_eq!(line.ends_with(','), i + 1 < entries.len(), "{line}");
        let (key, value) = body.trim_start().split_once(": ").unwrap();
        let address = u32::from_str_radix(key.trim_matches('"').strip_prefix("0x").unwrap(), 16).unwrap();
        assert!(address > last || i == 0, "ascending: {line}");
        last = address;
        let v: Value = serde_json::from_str(value).unwrap();
        assert!(["r", "w", "rw"].contains(&v["access"].as_str().unwrap()), "{line}");
        assert!(v["assumed_zero"].is_boolean(), "{line}");
        assert!(
            value.starts_with("{\"access\":\"")
                && value.contains(",\"phase\":\"")
                && value.contains(",\"assumed_zero\":")
        );
    }
    entries.len()
}

#[test]
#[ignore = "boots 68 million instructions and runs 8,000 ticks; run in release"]
fn menu_on_the_stock_image_prints_one_line_per_press_and_writes_the_table() {
    let flash = skip_unless!(repo_file("firmware-library/UP2718Q-full-1.bin"));
    let out = scratch("menu_stock").join("registers.json");
    let o = emu(&["menu", flash.to_str().unwrap(), "--write-registers", out.to_str().unwrap()]);
    assert_eq!(code(&o), 0, "{}", String::from_utf8_lossy(&o.stderr));
    let text = stdout(&o);
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!(lines.len(), 4, "{text}");
    for (line, name) in lines.iter().zip(["menu", "menu", "button 2", "exit"]) {
        let v: Value = serde_json::from_str(line).unwrap();
        assert_eq!(v["button"], name);
        assert!(line.starts_with(&format!("{{\"button\":\"{name}\",\"ran\":[")), "{line}");
        assert!(
            line.contains(",\"key_indexes\":[") && line.contains(",\"ui_state\":") && line.ends_with("\"}"),
            "{line}"
        );
    }
    assert!(check_table_format(&std::fs::read_to_string(out).unwrap()) > 100);
}
