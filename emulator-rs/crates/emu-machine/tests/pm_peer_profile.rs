//! The `pm_peer` group of a board profile. Default tier, no firmware. The KTC and GP27U profiles carry it with the
//! values the earlier reports established; no other embedded profile has one; every malformed group names its path.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{Board, embedded, embedded_ids};
use serde_json::{Value, json};

const KTC: &str = include_str!("../../../data/boards/ktc-m27p20p.json");

fn with(edit: impl FnOnce(&mut Value)) -> Result<Board, String> {
    let mut v: Value = serde_json::from_str(KTC).unwrap();
    edit(&mut v["pm_peer"]);
    Board::parse(&v.to_string()).map_err(|e| e.to_string())
}

fn refused(edit: impl FnOnce(&mut Value), path: &str) {
    let err = with(edit).expect_err("must be refused");
    assert!(err.contains(path), "error {err:?} does not name {path}");
}

#[test]
fn ktc_and_gp27u_carry_their_identity_word_and_the_masked_bank() {
    for (id, word, stop) in [("ktc-m27p20p", [0, 0, 0, 0x29], 0xa592), ("cooler-master-gp27u", [0, 0, 0, 0x20], 0xa55a)]
    {
        let p = embedded(id).unwrap().pm_peer().expect(id);
        // KTC also answers the PM's own verify ping 0xff/0xff.
        assert_eq!(p.answers.len(), if id == "ktc-m27p20p" { 2 } else { 1 }, "{id}: the hello (and the KTC ping)");
        let a = &p.answers[0];
        assert_eq!((a.class, a.command, a.payload.as_slice()), (0x70, 0xff, word.as_slice()), "{id}");
        assert_eq!((p.flash_offset.value, p.length.value, p.stop_pc.value), (0x10080, 0xff80, stop), "{id}");
        assert_eq!((p.masked[0].offset, p.masked[0].length), (0x163, 289), "{id}: the key range is masked");
        assert_eq!(p.status_codes["accepted"].value, 0x10);
        assert_eq!(p.status_codes["echo_mismatch"].value, 0x50);
        // The assumptions are recorded as such.
        assert_eq!((p.osc_hz.value, p.clocks_per_instruction.value, p.osc_hz.grade), (12_000_000, 12, 'I'), "{id}");
        assert!(!a.why.evidence.is_empty(), "{id}");
        assert_eq!(embedded(id).unwrap().status("pm_peer"), Some(emu_machine::Status::Proposed));
    }
}

#[test]
fn no_other_embedded_board_has_a_pm_peer_than_ktc_gp27u_and_dough() {
    for id in embedded_ids() {
        let has = embedded(id).unwrap().pm_peer().is_some();
        assert_eq!(has, ["ktc-m27p20p", "cooler-master-gp27u", "dough-spectrum-one"].contains(&id), "{id}");
    }
}

#[test]
fn a_null_group_or_a_child_of_the_ktc_profile_has_no_peer() {
    let mut v: Value = serde_json::from_str(KTC).unwrap();
    v["pm_peer"] = Value::Null;
    assert!(Board::parse(&v.to_string()).unwrap().pm_peer().is_none());
    let child = json!({"schema": "emu.board/1", "extends": "ktc-m27p20p", "id": "ktc-child", "name": "child"});
    assert!(Board::parse(&child.to_string()).unwrap().pm_peer().is_none(), "the group is per board");
}

#[test]
fn unknown_keys_are_errors_naming_their_path() {
    refused(|p| p["wat"] = json!(1), "$.pm_peer: unknown key \"wat\"");
    refused(|p| p["timing"]["baud"] = json!(1), "$.pm_peer.timing: unknown key \"baud\"");
    refused(
        |p| p["front_end"]["answers"][0]["reply"] = json!("x"),
        "$.pm_peer.front_end.answers[0]: unknown key \"reply\"",
    );
    refused(|p| p["pm_image"]["masked"][0]["x"] = json!(1), "$.pm_peer.pm_image.masked[0]: unknown key \"x\"");
    refused(
        |p| p["pm_image"]["flash_offset"]["unit"] = json!(1),
        "$.pm_peer.pm_image.flash_offset: unknown key \"unit\"",
    );
}

#[test]
fn every_value_needs_a_grade_and_evidence() {
    refused(
        |p| {
            p["timing"]["osc_hz"].as_object_mut().unwrap().remove("grade");
        },
        "$.pm_peer.timing.osc_hz: missing \"grade\"",
    );
    refused(|p| p["timing"]["osc_hz"]["grade"] = json!("X"), "$.pm_peer.timing.osc_hz.grade");
    refused(|p| p["timing"]["osc_hz"]["evidence"] = json!("  "), "$.pm_peer.timing.osc_hz.evidence");
    refused(
        |p| {
            p["front_end"]["answers"][0].as_object_mut().unwrap().remove("evidence");
        },
        "$.pm_peer.front_end.answers[0]: missing \"evidence\"",
    );
    refused(|p| p["pm_image"]["bank1_stub"]["grade"] = json!("CI"), "$.pm_peer.pm_image.bank1_stub.grade");
    refused(
        |p| {
            p["status"] = json!("guess");
        },
        "$.pm_peer.status",
    );
}

#[test]
fn an_unmasked_or_malformed_image_description_is_refused() {
    refused(|p| p["pm_image"]["masked"] = json!([]), "$.pm_peer.pm_image.masked: at least one range");
    refused(|p| p["pm_image"]["masked"][0]["length"] = json!(0), "$.pm_peer.pm_image.masked[0].length");
    refused(|p| p["pm_image"]["length"]["value"] = json!("0x10001"), "$.pm_peer.pm_image.length.value");
    refused(|p| p["pm_image"]["bank1_stub"]["to"] = json!("0x2800"), "$.pm_peer.pm_image.bank1_stub");
    refused(|p| p["pm_image"]["fill"]["value"] = json!(256), "$.pm_peer.pm_image.fill.value");
}

#[test]
fn malformed_answers_and_timing_are_refused() {
    refused(|p| p["front_end"]["answers"][0]["payload"] = json!("0"), "$.pm_peer.front_end.answers[0].payload");
    refused(|p| p["front_end"]["answers"][0]["class"] = json!(256), "$.pm_peer.front_end.answers[0].class");
    refused(
        |p| {
            let a = p["front_end"]["answers"][0].clone();
            p["front_end"]["answers"].as_array_mut().unwrap().push(a);
        },
        "$.pm_peer.front_end.answers[2]: class 0x70 command 0xff listed twice",
    );
    refused(
        |p| p["timing"]["ap_instructions_per_pm_instruction"]["value"] = json!(0),
        "ap_instructions_per_pm_instruction.value",
    );
    refused(
        |p| {
            p["boot"].as_object_mut().unwrap().remove("stop_pc");
        },
        "$.pm_peer.boot: missing \"stop_pc\"",
    );
}

#[test]
fn an_empty_answer_table_is_a_peer_that_never_answers() {
    let board = with(|p| p["front_end"]["answers"] = json!([])).unwrap();
    assert!(board.pm_peer().unwrap().answers.is_empty());
}

#[test]
fn gp27u_carries_its_five_posted_acknowledgements_as_flagged_assumptions() {
    let p = embedded("cooler-master-gp27u").unwrap().pm_peer().unwrap();
    let got: Vec<(u8, u8)> = p.acks.iter().map(|a| (a.class, a.command)).collect();
    assert_eq!(got, [(0x20, 0x0c), (0x20, 0x10), (0x40, 0x01), (0x20, 0x00), (0x20, 0x03)]);
    assert!(p.acks.iter().all(|a| a.why.grade == 'I' && a.why.evidence.contains("real chip's answer is unknown")));
    assert!(p.attach_by_default);
    // KTC: the same five, the PM-originated 0x20/0x14, 0x20/0x0b and 0x00/0x01.
    let ktc = embedded("ktc-m27p20p").unwrap();
    let got: Vec<(u8, u8)> = ktc.pm_peer().unwrap().acks.iter().map(|a| (a.class, a.command)).collect();
    assert_eq!(
        got,
        [
            (0x20, 0x14),
            (0x20, 0x0b),
            (0x20, 0x0c),
            (0x20, 0x03),
            (0x20, 0x10),
            (0x40, 0x01),
            (0x20, 0x00),
            (0x00, 0x01)
        ]
    );
    assert!(ktc.pm_peer().unwrap().acks.iter().all(|a| matches!(a.why.grade, 'C' | 'I')));
    // The evidence-only variant drops them and the opt-out drops the group.
    let b = embedded("cooler-master-gp27u").unwrap();
    assert!(b.clone().pm_peer_evidence_only().pm_peer().unwrap().acks.is_empty());
    let off = b.without_pm_peer();
    assert!(off.pm_peer().is_none() && off.pm_peer_disabled());
}

#[test]
fn acknowledgement_rows_are_validated() {
    refused(
        |p| p["front_end"]["ack_posted"] = json!([{"class": "0x20", "command": "0x0c", "grade": "I"}]),
        "$.pm_peer.front_end.ack_posted[0]: missing \"evidence\"",
    );
    refused(
        |p| {
            p["front_end"]["ack_posted"] =
                json!([{"class": "0x20", "command": "0x0c", "grade": "I", "evidence": "x", "payload": "00"}]);
        },
        "ack_posted[0]: unknown key \"payload\"",
    );
    refused(|p| p["attach_by_default"] = json!("yes"), "$.pm_peer.attach_by_default");
}
