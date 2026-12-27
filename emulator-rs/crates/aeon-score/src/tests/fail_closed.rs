//! End to end through `score`: fail-closed behaviour with recorded evidence, flag caps, the output record shape.

use std::fs;
use std::path::PathBuf;

use serde_json::{Value, json};

use super::dell;
use crate::ctx::sha256_hex;
use crate::grade::{Flag, Grade};
use crate::input::listing_function;
use crate::{Evidence, Run, score};

const PURE: &str =
    "bn.addi r1,r1,-0x8\nbn.sw 0x4(r1),r9\nbn.addi r3,r3,0x1\nbn.lwz r9,0x4(r1)\nbn.addi r1,r1,0x8\nbt.jr r9";

/// A scratch directory per test name (the process id keeps parallel runs apart).
fn scratch(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("aeon-score-{}-{name}", std::process::id()));
    fs::create_dir_all(&dir).expect("scratch dir");
    dir
}

/// Write an evidence file whose rungs 1 to 5 pass with real artefacts; `edit` may change the document.
fn evidence(name: &str, edit: impl FnOnce(&mut Value)) -> Evidence {
    let dir = scratch(name);
    fs::write(dir.join("artifact.txt"), "result").expect("artifact");
    let hash = sha256_hex(b"result");
    let pass =
        json!({"state": "pass", "artifact_path": "artifact.txt", "artifact": hash, "counts": {"pass": 1, "total": 1}});
    let mut doc = json!({
        "schema": "aeon.confidence_evidence/1",
        "toolchain": {"id": "ours-llvm-abcdef0", "flags": "-O2"},
        "rungs": {"1": pass, "2": pass, "3": pass, "4": pass, "5": pass, "7": pass},
    });
    edit(&mut doc);
    let path = dir.join("evidence.json");
    fs::write(&path, doc.to_string()).expect("evidence");
    Evidence::read(&path).expect("evidence parses")
}

fn run(text: &str, ev: &Evidence, flag: Flag) -> (Grade, Value) {
    let ctx = dell();
    let funcs = [listing_function(text, 0x1000, "f")];
    let (scored, doc) = score(&Run { ctx: &ctx, ev, flag }, &funcs);
    (scored[0].grade, doc)
}

fn caps(doc: &Value) -> Vec<&str> {
    doc["functions"]["f"]["caps"].as_array().expect("caps").iter().filter_map(Value::as_str).collect()
}

#[test]
fn with_complete_evidence_a_pure_t0_function_is_a() {
    let (g, doc) = run(PURE, &evidence("a", |_| {}), Flag::Off);
    assert_eq!(g, Grade::A);
    let f = &doc["functions"]["f"];
    assert_eq!(
        (f["class"].as_str(), f["max_tier"].as_str(), f["unseen_shapes"].as_u64()),
        (Some("pure"), Some("T0"), Some(0))
    );
    assert_eq!(f["rungs"]["0"]["state"], "pass");
    assert_eq!(f["silicon_record"]["state"], "none");
}

#[test]
fn no_evidence_at_all_is_d_with_input_missing() {
    let (g, doc) = run(PURE, &Evidence::default(), Flag::Off);
    assert_eq!(g, Grade::D);
    assert_eq!(caps(&doc), ["input-missing"]);
    assert_eq!(doc["toolchain"]["id"], "unknown");
}

#[test]
fn a_changed_artifact_is_d_with_a_hash_mismatch() {
    let ev = evidence("hash", |_| {});
    let dir = scratch("hash");
    fs::write(dir.join("artifact.txt"), "tampered").expect("rewrite");
    let (g, doc) = run(PURE, &ev, Flag::Off);
    assert_eq!(g, Grade::D);
    assert_eq!(caps(&doc), ["artifact-hash-mismatch"]);
    assert_eq!(doc["functions"]["f"]["rungs"]["3"]["state"], "missing");
}

#[test]
fn an_unreadable_artifact_is_d_with_input_missing() {
    let ev = evidence("gone", |d| d["rungs"]["3"]["artifact_path"] = json!("no-such-file"));
    let (g, doc) = run(PURE, &ev, Flag::Off);
    assert_eq!((g, caps(&doc)), (Grade::D, vec!["input-missing"]));
}

#[test]
fn a_pass_without_an_artifact_is_not_a_pass() {
    let ev = evidence("bare", |d| d["rungs"]["2"] = json!({"state": "pass"}));
    assert_eq!(run(PURE, &ev, Flag::Off).0, Grade::D);
}

#[test]
fn n_a_without_a_reason_is_missing() {
    let ev = evidence("nareason", |d| d["rungs"]["3"] = json!({"state": "n/a"}));
    assert_eq!(run(PURE, &ev, Flag::Off).0, Grade::D);
}

#[test]
fn a_stale_tiers_hash_is_d() {
    let ev = evidence("stale", |d| d["tiers_file_hash"] = json!("0".repeat(64)));
    let (g, doc) = run(PURE, &ev, Flag::Off);
    assert_eq!((g, caps(&doc)), (Grade::D, vec!["tiers-stale"]));
}

#[test]
fn a_failed_rung_is_d_whatever_else_passes() {
    let ev = evidence("failed", |d| d["rungs"]["4"] = json!({"state": "fail"}));
    assert_eq!(run(PURE, &ev, Flag::Off).0, Grade::D);
}

#[test]
fn a_function_with_no_rung_4_or_5_record_is_d_not_c() {
    let ev = evidence("no45", |d| {
        d["rungs"].as_object_mut().expect("rungs").remove("4");
        d["rungs"].as_object_mut().expect("rungs").remove("5");
    });
    assert_eq!(run(PURE, &ev, Flag::Off).0, Grade::D);
}

#[test]
fn a_t1_form_needs_the_flag_and_is_then_capped_at_b() {
    // bg.andi is T1 on the Dell (in stock code, never executed in the traces).
    let text = "bg.andi r3,r4,0xff\nbt.jr r9";
    let ev = evidence("t1", |_| {});
    assert_eq!(run(text, &ev, Flag::Off).0, Grade::D, "the flag is off: the record and the build disagree");
    let (g, doc) = run(text, &ev, Flag::T1);
    assert_eq!((g, caps(&doc)), (Grade::B, vec!["flag-T1"]));
    assert_eq!(doc["unconfirmed_forms"], json!(["bg.andi"]));
    assert_eq!(doc["functions"]["f"]["admitted_unconfirmed"][0]["tier"], "T1");
}

#[test]
fn mmio_forms_cap_at_b_with_all_evidence() {
    for text in
        ["bg.movhi r3,0xa000\nbg.ori r3,r3,0x1000\nbn.sw 0x4(r3),r4\nbt.jr r9", "bg.mtspr r0,r3,0x4800\nbt.jr r9"]
    {
        let (g, doc) = run(text, &evidence("mmio", |_| {}), Flag::Off);
        let f = &doc["functions"]["f"];
        assert_eq!((f["class"].as_str(), caps(&doc)), (Some("mmio"), vec!["mmio-no-model-evidence"]), "{text}");
        assert_eq!(g, Grade::B, "{text}");
    }
}

#[test]
fn a_declared_class_can_only_make_the_class_stricter() {
    let ev = evidence("declared", |d| d["functions"] = json!({"f": {"class": "mmio"}}));
    let (_, doc) = run(PURE, &ev, Flag::Off);
    assert_eq!(doc["functions"]["f"]["class"], "mmio");
    let ev = evidence("declared2", |d| d["functions"] = json!({"f": {"class": "pure"}}));
    let (_, doc) = run("bn.lwz r4,0x0(r3)\nbt.jr r9", &ev, Flag::Off);
    assert_eq!(doc["functions"]["f"]["class"], "mmio", "declaring pure does not hide an unbounded pointer");
}

#[test]
fn undecodable_input_is_d_and_class_is_reported_as_the_strictest() {
    let (g, doc) = run(".word 0xff\nbt.jr r9", &evidence("word", |_| {}), Flag::Off);
    assert_eq!((g, doc["functions"]["f"]["class"].as_str()), (Grade::D, Some("mmio")));
    assert_eq!(caps(&doc), ["class-undetermined"]);
}

#[test]
fn the_record_carries_every_mandatory_limit_and_the_board() {
    let (_, doc) = run(PURE, &evidence("limits", |_| {}), Flag::Off);
    let limits: Vec<&str> =
        doc["functions"]["f"]["limits"].as_array().expect("limits").iter().filter_map(Value::as_str).collect();
    for want in crate::record::MANDATORY {
        assert!(limits.contains(&want), "{want}");
    }
    assert_eq!(
        (doc["schema"].as_str(), doc["board"].as_str()),
        (Some("aeon.confidence_score/1"), Some("dell-up2718q"))
    );
    assert_eq!(doc["tiers_file_hash"].as_str().map(str::len), Some(64));
}

#[test]
fn a_non_reference_board_is_capped_and_says_so() {
    let ctx = crate::Ctx::load(&super::root(), "ktc-m27p20p").expect("ktc");
    let funcs = [listing_function(PURE, 0x1000, "f")];
    let ev = evidence("ktc", |_| {});
    let (scored, doc) = score(&Run { ctx: &ctx, ev: &ev, flag: Flag::Off }, &funcs);
    assert_eq!(scored[0].grade, Grade::D, "inherited tiers are capped at T1, so the default policy refuses T0 forms");
    let (scored, doc2) = score(&Run { ctx: &ctx, ev: &ev, flag: Flag::T1 }, &funcs);
    assert_eq!(scored[0].grade, Grade::B);
    assert!(doc["functions"]["f"]["limits"].as_array().expect("l").contains(&json!("board-tier-unverified")));
    assert_eq!(doc2["functions"]["f"]["max_tier"], "T1");
}
