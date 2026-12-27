//! The `emu` binary on a synthetic flash (zeros: a `bn.nop` sled). No firmware needed; skipped only if `registers.json`
//! cannot be found.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, emu_dell, have_registers, scratch, stdout, synthetic_flash};
use serde_json::Value;

macro_rules! setup {
    ($name:expr) => {{
        if !have_registers() {
            return;
        }
        let dir = scratch($name);
        let flash = synthetic_flash(&dir);
        (dir, flash.to_str().unwrap().to_owned())
    }};
}

#[test]
fn usage_errors_exit_2() {
    assert_eq!(code(&emu(&[])), 2);
    assert_eq!(code(&emu(&["bogus"])), 2);
    assert_eq!(code(&emu(&["run"])), 2);
    let missing = emu(&["info", "/no/such/flash.bin"]);
    assert_eq!(code(&missing), 2);
    assert!(String::from_utf8_lossy(&missing.stderr).contains("cannot read"));
    assert_eq!(code(&emu(&["--help"])), 0);
}

#[test]
fn run_without_a_stop_condition_is_usage() {
    let (_d, flash) = setup!("run_usage");
    assert_eq!(code(&emu_dell(&["run", &flash])), 2);
    assert_eq!(code(&emu_dell(&["run", &flash, "--steps", "5", "--until-pc", "0x100"])), 2);
    assert_eq!(code(&emu_dell(&["run", &flash, "--steps", "5", "--signal", "dp4k60"])), 2, "--signal needs --ticks");
    for flag in ["--events", "--source"] {
        let out = emu_dell(&["run", &flash, "--steps", "5", flag, &flash]);
        assert_eq!(code(&out), 2, "{flag} would be ignored without --ticks");
    }
}

#[test]
fn a_wrong_size_image_is_refused_with_exit_2() {
    if !have_registers() {
        return;
    }
    let dir = scratch("short");
    let path = dir.join("short.bin");
    std::fs::write(&path, [0u8; 16]).unwrap();
    assert_eq!(code(&emu(&["run", path.to_str().unwrap(), "--steps", "1"])), 2);
}

#[test]
fn step_and_run_count_whole_blocks() {
    let (_d, flash) = setup!("step");
    let o = emu_dell(&["step", &flash, "10"]);
    assert_eq!(code(&o), 0);
    assert!(stdout(&o).contains("pc 0x000001c0  icount 64  phase stage1"), "{}", stdout(&o));
    let o = emu_dell(&["run", &flash, "--steps", "65"]);
    assert!(stdout(&o).contains("icount 128"), "{}", stdout(&o));
}

#[test]
fn step_trace_prints_one_line_per_block() {
    let (_d, flash) = setup!("trace");
    let o = emu_dell(&["step", &flash, "100", "--trace"]);
    let text = stdout(&o);
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!(lines.len(), 3, "{text}");
    assert!(lines[0].contains("0x00000100") && lines[0].contains("bn.nop") && lines[0].contains("(+64)"), "{text}");
    assert!(lines[1].contains("0x000001c0"), "{text}");
}

#[test]
fn an_emulation_stop_exits_1_and_names_the_address() {
    let (_d, flash) = setup!("stop");
    let o = emu_dell(&["run", &flash, "--until-pc", "0x5000000", "--limit", "200"]);
    assert_eq!(code(&o), 1);
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(err.contains("emulation stopped") && err.contains("pc 0x"), "{err}");
}

#[test]
fn hash_json_matches_the_golden_record() {
    let (_d, flash) = setup!("golden");
    let o = emu_dell(&["hash", &flash, "--steps", "64", "--json"]);
    assert_eq!(code(&o), 0);
    let got: Value = serde_json::from_str(&stdout(&o)).unwrap();
    let golden: Value = serde_json::from_str(include_str!("golden/hash_zero_64.json")).unwrap();
    assert_eq!(got, golden);
    let keys: Vec<&str> = got.as_object().unwrap().keys().map(String::as_str).collect();
    assert_eq!(
        keys,
        [
            "dram_sha256",
            "executed_len",
            "f",
            "icount",
            "interrupts",
            "latch",
            "next_event",
            "pc",
            "phase",
            "r",
            "skipped_delays",
            "sprs",
            "sram_sha256",
            "tag",
            "xip"
        ]
    );
}

#[test]
fn compare_reports_equal_and_names_differing_fields() {
    let (dir, flash) = setup!("compare");
    let write = |name: &str, steps: &str| {
        let path = dir.join(name);
        std::fs::write(&path, emu_dell(&["hash", &flash, "--steps", steps, "--json"]).stdout).unwrap();
        path.to_str().unwrap().to_owned()
    };
    let (a, b, c) = (write("a.json", "64"), write("b.json", "64"), write("c.json", "128"));
    let same = emu(&["compare", &a, &b]);
    assert_eq!(code(&same), 0);
    assert!(stdout(&same).starts_with("equal at icount 64"), "{}", stdout(&same));
    let diff = emu(&["compare", &a, &c]);
    assert_eq!(code(&diff), 1);
    let text = stdout(&diff);
    assert!(text.contains("pc, icount, executed_len"), "{text}");
    assert_eq!(code(&emu(&["compare", &a, "/no/such.json"])), 2);
}

#[test]
fn compare_picks_the_record_with_the_same_icount_from_json_lines() {
    let (dir, flash) = setup!("lines");
    let mut lines = String::new();
    for steps in ["64", "128", "192"] {
        lines += &String::from_utf8(emu_dell(&["hash", &flash, "--steps", steps, "--json"]).stdout).unwrap();
    }
    let many = dir.join("many.jsonl");
    std::fs::write(&many, lines).unwrap();
    let one = dir.join("one.json");
    std::fs::write(&one, emu_dell(&["hash", &flash, "--steps", "128", "--json"]).stdout).unwrap();
    let (one, many) = (one.to_str().unwrap(), many.to_str().unwrap());
    assert_eq!(code(&emu(&["compare", one, many])), 0);
    assert_eq!(code(&emu(&["compare", many, one])), 0);
}

#[test]
fn snapshot_then_restore_equals_a_straight_run() {
    let (dir, flash) = setup!("snap");
    let snap = dir.join("m.snap");
    let s = emu_dell(&["snapshot", &flash, "--steps", "64", "-o", snap.to_str().unwrap()]);
    assert_eq!(code(&s), 0, "{}", String::from_utf8_lossy(&s.stderr));
    let restored = emu_dell(&["restore", &flash, snap.to_str().unwrap(), "--steps", "64", "--json"]);
    assert_eq!(code(&restored), 0);
    let straight = emu_dell(&["hash", &flash, "--steps", "128", "--json"]);
    let (a, b) = (dir.join("a.json"), dir.join("b.json"));
    std::fs::write(&a, &restored.stdout).unwrap();
    std::fs::write(&b, &straight.stdout).unwrap();
    let cmp = emu(&["compare", a.to_str().unwrap(), b.to_str().unwrap()]);
    assert_eq!(code(&cmp), 0, "{}", stdout(&cmp));
    let bad = dir.join("bad.snap");
    std::fs::write(&bad, b"not a snapshot").unwrap();
    assert_eq!(code(&emu_dell(&["restore", &flash, bad.to_str().unwrap()])), 2);
}

#[test]
fn decode_reads_hex_and_files() {
    let o = emu(&["decode", "85 29 000000", "--pc", "0x100"]);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    assert!(text.contains("0x00000100") && text.contains("bt.jr") && text.contains("r9"), "{text}");
    assert!(text.contains("0x00000102") && text.contains("bn.nop"), "{text}");
    assert_eq!(code(&emu(&["decode", "xyz"])), 2);
    let dir = scratch("decode");
    let file = dir.join("code.bin");
    std::fs::write(&file, [0x85, 0x29]).unwrap();
    assert!(stdout(&emu(&["decode", file.to_str().unwrap()])).contains("bt.jr"));
}

#[test]
fn info_describes_the_image() {
    let (_d, flash) = setup!("info");
    let text = stdout(&emu(&["info", &flash]));
    assert!(text.contains("16 MiB, as required") && text.contains("registers.json"), "{text}");
}
