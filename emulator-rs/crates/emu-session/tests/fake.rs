//! Default tier: the golden transcript on the synthetic board, and the checks the transcript cannot show.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, check_golden, fixtures, transcript};
use serde_json::Value;

fn run_fake(name: &str) -> Vec<String> {
    let dir = Dir::new(name);
    let (flash, board) = fixtures(&dir.0);
    let scratch = dir.0.join("scratch");
    let input = include_str!("golden/fake.in.jsonl");
    transcript(input, &scratch, &[("{FLASH}", flash.to_str().unwrap()), ("{BOARD}", board.to_str().unwrap())])
}

#[test]
fn the_fake_board_transcript_matches_the_golden_file() {
    check_golden("fake.out.jsonl", &run_fake("golden"));
}

#[test]
fn the_same_requests_give_the_same_lines() {
    assert_eq!(run_fake("det_a"), run_fake("det_b"));
}

#[test]
fn every_line_is_one_schema_object_and_errors_carry_a_code() {
    for line in run_fake("shape") {
        let v: Value = serde_json::from_str(&line).unwrap();
        assert_eq!(v["schema"], "emu.serve/2", "{line}");
        if v["ok"].as_bool().unwrap() {
            assert!(v["result"].is_object(), "{line}");
        } else {
            assert!(v["error"]["code"].is_string() && v["error"]["message"].is_string(), "{line}");
        }
    }
}

fn run_phase2(name: &str) -> Vec<String> {
    let dir = Dir::new(name);
    let (flash, board) = fixtures(&dir.0);
    let input = include_str!("golden/phase2.in.jsonl");
    transcript(
        input,
        &dir.0.join("scratch"),
        &[("{FLASH}", flash.to_str().unwrap()), ("{BOARD}", board.to_str().unwrap())],
    )
}

#[test]
fn the_phase_2_transcript_matches_the_golden_file() {
    check_golden("phase2.out.jsonl", &run_phase2("p2_golden"));
}

#[test]
fn the_phase_2_requests_give_the_same_lines_twice() {
    assert_eq!(run_phase2("p2_a"), run_phase2("p2_b"));
}
