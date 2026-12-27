//! A restore puts back the event schedule of the state: a snapshot holds only its cursors. The `poke` event
//! of the synthetic board stores 1 at SRAM base + 4, so a memory read shows which schedule ran.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, fixtures, transcript};
use serde_json::{Value, json};

const RUN: &str = r#"{"op":"run","ticks":500}"#;
const POKED: &str = r#"{"op":"mem","address":"0xb0000004","length":4}"#;
const SAVE: &str = r#"{"op":"snapshot","name":"a"}"#;
const BACK: &str = r#"{"op":"restore","name":"a"}"#;
const YES: &str = "01000000";
// SRAM starts filled with 0x5a.
const NO: &str = "5a5a5a5a";

/// An `events` request with one event per entry, at that many instructions after the attach (a `run` here is 2500).
fn attach(entries: &[(u64, &str)]) -> String {
    let list: Vec<Value> = entries.iter().map(|(at, e)| json!({"at": {"insns": at}, "event": e})).collect();
    json!({"op": "events", "schedule": {"schema": "emu.events/1", "events": list}}).to_string()
}

/// A fresh server over the files in `dir`, loaded, then the lines; the responses after the `load`, all of them good.
fn session(dir: &Dir, lines: &[&str]) -> Vec<Value> {
    let (flash, board) = fixtures(&dir.0);
    let load = json!({"op": "load", "image": flash.to_str().unwrap(), "board": board.to_str().unwrap()}).to_string();
    let mut input = vec![load.as_str()];
    input.extend(lines);
    let out = transcript(&input.join("\n"), &dir.0.join("scratch"), &[]);
    let replies: Vec<Value> = out.iter().map(|l| serde_json::from_str(l).unwrap()).collect();
    for r in &replies {
        assert_eq!(r["ok"], true, "{r}");
    }
    assert_eq!(replies.len(), lines.len() + 1);
    replies.into_iter().skip(1).collect()
}

fn poked(r: &Value) -> &str {
    r["result"]["hex"].as_str().unwrap()
}

#[test]
fn a_restore_to_before_a_schedule_takes_it_off() {
    let dir = Dir::new("sched_before");
    let late = attach(&[(1000, "poke")]);
    let r = session(&dir, &[SAVE, &late, BACK, RUN, POKED]);
    assert_eq!(poked(&r[4]), NO, "the later schedule did not start over");
}

#[test]
fn a_restore_brings_back_the_schedule_a_later_one_replaced() {
    let dir = Dir::new("sched_replaced");
    let first = attach(&[(1000, "poke")]);
    // no entry, so the old cursors fit it and nothing was refused; and a longer one, whose cursors do not fit
    for later in [attach(&[]), attach(&[(100_000_000, "key_press_menu"), (200_000_000, "key_release_all")])] {
        let r = session(&dir, &[&first, SAVE, &later, BACK, RUN, POKED]);
        assert_eq!(poked(&r[5]), YES);
    }
    let after = attach(&[(100, "key_press_menu")]);
    let r = session(&dir, &[&after, RUN, SAVE, &first, BACK, RUN, POKED]);
    assert_eq!(poked(&r[6]), NO, "cursors past the later schedule: the restore still works and drops it");
}

#[test]
fn a_state_file_carries_its_schedule() {
    let dir = Dir::new("sched_file");
    let first = attach(&[(1000, "poke")]);
    session(&dir, &[&first, r#"{"op":"snapshot","name":"a","path":"a.state"}"#]);
    let back = r#"{"op":"restore","path":"a.state"}"#;
    let r = session(&dir, &[back, RUN, POKED]);
    assert_eq!(poked(&r[2]), YES, "a new session has no schedule of its own");
    let other = attach(&[]);
    let r = session(&dir, &[&other, back, RUN, POKED]);
    assert_eq!(poked(&r[3]), YES);
    let file = emu_core::dump::read(dir.0.join("scratch/a.state")).unwrap();
    let side_len = emu_machine::statefile::info(&file).unwrap().extra_len;
    let side: Value = serde_json::from_slice(&file[file.len() - side_len..]).unwrap();
    assert!(side["source"]["schedule"].as_str().unwrap().contains("poke"), "what `emu restore` reads");
}
