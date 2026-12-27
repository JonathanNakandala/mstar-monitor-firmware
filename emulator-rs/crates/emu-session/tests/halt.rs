//! Default tier: a machine that stops (a read of a register no table lists) is an error line, not the end of the server; the
//! report shows where, and a restore brings the machine back.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, check_golden, fault_fixtures, transcript};
use serde_json::Value;

fn run_fault(name: &str) -> Vec<String> {
    let dir = Dir::new(name);
    let (flash, board) = fault_fixtures(&dir.0);
    let input = include_str!("golden/fault.in.jsonl");
    transcript(
        input,
        &dir.0.join("scratch"),
        &[("{FLASH}", flash.to_str().unwrap()), ("{BOARD}", board.to_str().unwrap())],
    )
}

#[test]
fn the_fault_transcript_matches_the_golden_file() {
    check_golden("fault.out.jsonl", &run_fault("fault_golden"));
}

#[test]
fn a_stopped_machine_refuses_to_run_reports_where_and_restores() {
    let lines: Vec<Value> = run_fault("fault_checks").iter().map(|l| serde_json::from_str(l).unwrap()).collect();
    let by = |id: u64| lines.iter().find(|v| v["id"] == id).unwrap();
    assert_eq!(by(5)["error"]["code"], "emulator", "{}", by(5));
    assert!(by(5)["error"]["message"].as_str().unwrap().contains("unknown register"));
    assert!(by(6)["result"]["halted"].is_string());
    for id in [7, 8, 9] {
        assert_eq!(by(id)["error"]["code"], "halted", "{}", by(id));
    }
    assert_eq!(by(10)["ok"], true, "reads still work on a stopped machine");
    let text = by(12)["result"]["text"].as_str().unwrap();
    assert!(text.starts_with("reason: unknown register"), "{text}");
    assert!(
        text.contains("board: serve-fake") && !text.contains("image sha256") && !text.contains("build id"),
        "{text}"
    );
    assert_eq!(by(14)["ok"], true);
    assert!(by(15)["result"]["halted"].is_null(), "a restore clears the stop");
    assert_eq!(by(16)["ok"], true);
}

/// Sends lines to a fresh server on the fault board and returns the responses as values.
fn ask(name: &str, lines: &[&str]) -> Vec<Value> {
    let dir = Dir::new(name);
    let (flash, board) = fault_fixtures(&dir.0);
    let load = format!(
        r#"{{"op":"load","image":{},"board":{}}}"#,
        serde_json::to_string(flash.to_str().unwrap()).unwrap(),
        serde_json::to_string(board.to_str().unwrap()).unwrap()
    );
    let mut input = vec![load];
    input.extend(lines.iter().map(|l| (*l).to_owned()));
    let out = transcript(&input.join("\n"), &dir.0.join("scratch"), &[]);
    out.iter().skip(1).map(|l| serde_json::from_str(l).unwrap()).collect()
}

#[test]
fn run_until_halt_makes_a_stop_an_ordinary_end_and_without_it_an_error() {
    let with = ask(
        "until_halt",
        &[
            r#"{"op":"event","name":"poke"}"#,
            r#"{"op":"run_until","ticks":100,"until":[{"kind":"halt"}]}"#,
            r#"{"op":"run","ticks":1}"#,
            r#"{"op":"drain"}"#,
        ],
    );
    assert_eq!(with[1]["result"]["reason"], "halt", "{}", with[1]);
    assert!(with[1]["result"]["message"].as_str().unwrap().contains("unknown register"));
    assert_eq!(with[2]["error"]["code"], "halted", "the machine is stopped all the same");
    let kinds: Vec<&str> =
        with[3]["result"]["events"].as_array().unwrap().iter().map(|e| e["kind"].as_str().unwrap()).collect();
    assert!(kinds.contains(&"halt") && kinds.contains(&"posted"), "{kinds:?}");
    let without = ask("until_no_halt", &[r#"{"op":"event","name":"poke"}"#, r#"{"op":"run_until","ticks":100}"#]);
    assert_eq!(without[1]["error"]["code"], "emulator", "{}", without[1]);
}
