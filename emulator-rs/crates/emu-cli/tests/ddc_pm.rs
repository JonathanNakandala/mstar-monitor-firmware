//! `emu ddc` and `emu pm`: usage errors on a made-up flash image, and a short standby run on a real one (skipped without it).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, emu_dell, have_registers, scratch, stdout, synthetic_flash};
use emu_testkit::{repo_file, skip_unless};
use serde_json::Value;
use std::path::PathBuf;

fn dump() -> Option<PathBuf> {
    repo_file("firmware-library/UP2718Q-full-1.bin")
}

fn json_lines(text: &str) -> Vec<Value> {
    text.lines().filter(|l| l.starts_with('{')).map(|l| serde_json::from_str(l).unwrap()).collect()
}

#[test]
fn ddc_needs_a_message_and_valid_hex() {
    if !have_registers() {
        return;
    }
    let flash = synthetic_flash(&scratch("ddc_usage"));
    let flash = flash.to_str().unwrap();
    assert_eq!(code(&emu(&["ddc", flash])), 2);
    let bad = emu(&["ddc", flash, "--msg", "abc"]);
    assert_eq!(code(&bad), 2);
    assert!(String::from_utf8_lossy(&bad.stderr).contains("not a hex payload"));
    assert_eq!(code(&emu(&["ddc", flash, "--get-vcp", "300"])), 2);
}

#[test]
fn ddc_on_an_image_that_never_reaches_the_main_loop_stops_with_the_address() {
    if !have_registers() {
        return;
    }
    let flash = synthetic_flash(&scratch("ddc_stop"));
    let o = emu_dell(&["ddc", flash.to_str().unwrap(), "--msg", "0110", "--limit", "1000"]);
    assert_eq!(code(&o), 1, "{}", String::from_utf8_lossy(&o.stderr));
    assert!(String::from_utf8_lossy(&o.stderr).contains("emulation stopped"));
}

#[test]
fn pm_rejects_an_unknown_scenario_and_a_short_image() {
    let dir = scratch("pm_usage");
    let flash = synthetic_flash(&dir);
    let flash = flash.to_str().unwrap();
    assert_eq!(code(&emu(&["pm", flash, "--only", "volume"])), 2);
    let tiny = dir.join("tiny.bin");
    std::fs::write(&tiny, [0u8; 100]).unwrap();
    assert_eq!(code(&emu(&["pm", tiny.to_str().unwrap(), "--only", "power", "--short"])), 2);
}

#[test]
fn pm_only_selects_scenarios() {
    let flash = skip_unless!(dump());
    let o = emu(&["pm", flash.to_str().unwrap(), "--short", "--only", "stub", "--only", "standby", "--json"]);
    assert_eq!(code(&o), 0);
    let got = json_lines(&stdout(&o)).remove(0);
    assert_eq!(got["seen"].as_array().unwrap().len(), 1);
    assert_eq!(got["stub"]["steps"], 72);
}
