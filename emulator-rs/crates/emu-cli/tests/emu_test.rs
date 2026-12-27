//! `emu test` as a process: scenario files in, one JSON report on stdout, exit status 0 pass, 1 fail, 2 error. The synthetic board
//! of the session crate's tests, so no firmware is needed.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
#[path = "../../emu-session/tests/common/mod.rs"]
mod fake;

use serde_json::Value;
use std::process::Command;

fn emu_test(dir: &fake::Dir, files: &[&str], extra: &[&str]) -> (Option<i32>, Value) {
    let (flash, board) = fake::fixtures(&dir.0);
    let scratch = dir.0.join("scratch");
    let out = Command::new(env!("CARGO_BIN_EXE_emu"))
        .arg("test")
        .args(files)
        .args(["--scratch", scratch.to_str().unwrap(), "--var"])
        .arg(format!("FLASH={}", flash.display()))
        .arg("--var")
        .arg(format!("BOARD={}", board.display()))
        .args(extra)
        .output()
        .unwrap();
    let report = serde_json::from_slice(&out.stdout).unwrap_or(Value::Null);
    (out.status.code(), report)
}

fn write(dir: &fake::Dir, name: &str, text: &str) -> String {
    let p = dir.0.join(name);
    std::fs::write(&p, text).unwrap();
    p.to_str().unwrap().to_owned()
}

#[test]
fn the_exit_status_is_0_for_a_pass_1_for_a_failed_expectation_and_2_for_an_error() {
    let dir = fake::Dir::new("emu_test");
    let load = "{\"op\":\"load\",\"image\":\"{FLASH}\",\"board\":\"{BOARD}\"}\n";
    let pass = write(&dir, "pass.jsonl", &format!("{load}{{\"expect\":\"no_halt\"}}\n"));
    let fail = write(&dir, "fail.jsonl", &format!("{load}{{\"expect\":\"tick\",\"equals\":99}}\n"));
    let error = write(&dir, "error.jsonl", &format!("{load}{{\"op\":\"run\"}}\n"));
    let (code, r) = emu_test(&dir, &[&pass], &[]);
    assert_eq!((code, r["exit"].as_u64(), r["summary"]["passed"].as_u64()), (Some(0), Some(0), Some(1)), "{r}");
    assert_eq!(r["schema"], "emu.test/1");
    let (code, r) = emu_test(&dir, &[&pass, &fail], &[]);
    assert_eq!((code, r["summary"]["failed_expectations"].as_u64()), (Some(1), Some(1)), "{r}");
    let (code, r) = emu_test(&dir, &[&pass, &fail, &error], &[]);
    assert_eq!((code, r["summary"]["errors"].as_u64()), (Some(2), Some(1)), "{r}");
    let (code, _) = emu_test(&dir, &[&pass, "/no/such/scenario.jsonl"], &[]);
    assert_eq!(code, Some(2), "an unreadable file is an error");
}

#[test]
fn the_scenario_of_the_session_tests_gives_the_golden_report() {
    let dir = fake::Dir::new("emu_test_golden");
    let file = write(&dir, "scenario.jsonl", include_str!("../../emu-session/tests/golden/scenario.in.jsonl"));
    let (code, r) = emu_test(&dir, &[&file], &[]);
    assert_eq!(code, Some(1));
    let mut s = r["scenarios"][0].clone();
    s["file"] = Value::from("scenario.jsonl");
    let want: Value = serde_json::from_str(include_str!("../../emu-session/tests/golden/scenario.out.jsonl")).unwrap();
    assert_eq!(s, want);
}
