//! Evidence subjects: `n/a` on rungs 4, 5 and 7 is `missing` for built code; a stock subject
//! uses the 4S and 7S records and accepts only rung 5 `n/a` with reason `stock-is-the-anchor`.

use std::fs;

use serde_json::{Value, json};

use super::dell;
use crate::ctx::sha256_hex;
use crate::grade::{Flag, Grade};
use crate::input::listing_function;
use crate::{Evidence, Run, score};

const PURE: &str =
    "bn.addi r1,r1,-0x8\nbn.sw 0x4(r1),r9\nbn.addi r3,r3,0x1\nbn.lwz r9,0x4(r1)\nbn.addi r1,r1,0x8\nbt.jr r9";

fn pass(counts: (u64, u64)) -> Value {
    let hash = sha256_hex(b"result");
    json!({"state": "pass", "artifact_path": "artifact.txt", "artifact": hash, "counts": {"pass": counts.0, "total": counts.1}})
}

/// A stock-subject document: rungs 1 to 3 pass, 4S passes, 5 is the anchor `n/a`, 7S passes with 3 of 3 calls clean.
fn stock_doc() -> Value {
    json!({
        "schema": "aeon.confidence_evidence/1",
        "subject": "stock",
        "toolchain": {"id": "stock-gcc-4.1.2", "flags": "stock"},
        "rungs": {"1": pass((1, 1)), "2": pass((1, 1)), "3": pass((1, 1)), "4S": pass((64, 64)), "7S": pass((3, 3)),
                  "5": {"state": "n/a", "reason": "stock-is-the-anchor"}},
    })
}

/// A built-subject document: rungs 1 to 5 and 7 pass.
fn built_doc() -> Value {
    json!({
        "schema": "aeon.confidence_evidence/1",
        "toolchain": {"id": "ours-llvm-abcdef0", "flags": "-O2"},
        "rungs": {"1": pass((1, 1)), "2": pass((1, 1)), "3": pass((1, 1)), "4": pass((1, 1)), "5": pass((1, 1)), "7": pass((1, 1))},
    })
}

fn load(name: &str, edit: impl FnOnce(&mut Value)) -> Result<Evidence, String> {
    let dir = std::env::temp_dir().join(format!("aeon-score-{}-subj-{name}", std::process::id()));
    fs::create_dir_all(&dir).expect("dir");
    fs::write(dir.join("artifact.txt"), "result").expect("artifact");
    let mut doc = if name.starts_with("stock") { stock_doc() } else { built_doc() };
    edit(&mut doc);
    fs::write(dir.join("evidence.json"), doc.to_string()).expect("evidence");
    Evidence::read(&dir.join("evidence.json"))
}

fn grade_of(text: &str, name: &str, edit: impl FnOnce(&mut Value)) -> (Grade, Value) {
    let ev = load(name, edit).expect("evidence parses");
    let (scored, doc) = score(&Run { ctx: &dell(), ev: &ev, flag: Flag::Off }, &[listing_function(text, 0x1000, "f")]);
    (scored[0].grade, doc["functions"]["f"].clone())
}

fn state(rec: &Value, rung: &str) -> String {
    rec["rungs"][rung]["state"].as_str().expect("state").to_owned()
}

#[test]
fn built_code_cannot_hold_n_a_on_rungs_4_5_or_7() {
    assert_eq!(grade_of(PURE, "built-base", |_| {}).0, Grade::A);
    for (rung, extra) in [("4", "no matter that 5 passes"), ("5", "no matter that 4 passes"), ("7", "pure needs no 7")]
    {
        let (g, rec) = grade_of(PURE, &format!("built-na{rung}"), |d| {
            d["rungs"][rung] = json!({"state": "n/a", "reason": "anything"});
        });
        assert_eq!((g, state(&rec, rung).as_str()), (Grade::D, "missing"), "rung {rung}: {extra}");
        assert_eq!(rec["caps"], json!(["input-missing"]));
    }
}

#[test]
fn n_a_on_other_rungs_is_unchanged_for_built_code() {
    let (g, rec) = grade_of(PURE, "built-na6", |d| d["rungs"]["6"] = json!({"state": "n/a", "reason": "optional"}));
    assert_eq!((g, state(&rec, "6").as_str()), (Grade::A, "n/a"));
}

#[test]
fn a_stock_function_with_4s_and_the_anchor_n_a_is_scored_and_marked() {
    let (g, rec) = grade_of(PURE, "stock-pure", |_| {});
    assert_eq!(g, Grade::A);
    assert_eq!((rec["subject"].as_str(), rec["rungs"]["4"]["variant"].as_str()), (Some("stock"), Some("4S")));
    assert_eq!((state(&rec, "5").as_str(), rec["rungs"]["5"]["reason"].as_str()), ("n/a", Some("stock-is-the-anchor")));
    assert_eq!(rec["rungs"]["7"]["variant"].as_str(), Some("7S"));
}

#[test]
fn a_stock_rung_5_n_a_needs_exactly_the_anchor_reason() {
    for reason in ["no reason really", "stock is the anchor", ""] {
        let (g, rec) =
            grade_of(PURE, "stock-badreason", |d| d["rungs"]["5"] = json!({"state": "n/a", "reason": reason}));
        // 4S passes, but a refused record is `missing` and any missing rung fails closed.
        assert_eq!(
            (g, state(&rec, "5").as_str(), rec["caps"].clone()),
            (Grade::D, "missing", json!(["input-missing"])),
            "{reason}"
        );
    }
}

#[test]
fn a_stock_n_a_on_4s_or_7s_is_missing() {
    for (slot, rung) in [("4S", "4"), ("7S", "7")] {
        let (g, rec) = grade_of(PURE, &format!("stock-na{rung}"), |d| {
            d["rungs"][slot] = json!({"state": "n/a", "reason": "stock-is-the-anchor"});
        });
        assert_eq!((g, state(&rec, rung).as_str()), (Grade::D, "missing"), "{slot}");
    }
}

#[test]
fn a_stock_subject_ignores_the_plain_rung_4_and_7_records() {
    let (g, rec) = grade_of(PURE, "stock-plain", |d| {
        d["rungs"]["4"] = pass((1, 1));
        d["rungs"]["7"] = pass((1, 1));
        d["rungs"].as_object_mut().expect("rungs").remove("4S");
    });
    assert_eq!((g, state(&rec, "4").as_str()), (Grade::D, "missing"));
    // and the built subject ignores a 4S record
    let (g, rec) = grade_of(PURE, "built-4s", |d| {
        d["rungs"]["4S"] = pass((1, 1));
        d["rungs"].as_object_mut().expect("rungs").remove("4");
        d["rungs"].as_object_mut().expect("rungs").remove("5");
    });
    assert_eq!((g, state(&rec, "4").as_str()), (Grade::D, "missing"));
}

#[test]
fn a_stock_function_with_4s_not_run_is_c_and_one_that_failed_is_d() {
    let (g, rec) = grade_of(PURE, "stock-notrun", |d| {
        d["rungs"]["4S"] = json!({"state": "not_run", "reason": "no-reference-semantics"});
    });
    assert_eq!(g, Grade::C);
    assert_eq!(rec["rungs"]["4"]["reason"], "no-reference-semantics", "the writer's reason reaches the record");
    let (g, _) = grade_of(PURE, "stock-fail", |d| d["rungs"]["4S"] = json!({"state": "fail"}));
    assert_eq!(g, Grade::D);
}

#[test]
fn a_stock_state_function_needs_a_clean_7s_to_reach_a() {
    let sets = |d: &mut Value| d["functions"] = json!({"f": {"class": "stock_state"}});
    assert_eq!(grade_of(PURE, "stock-ss", sets).0, Grade::A);
    let none = |d: &mut Value| {
        sets(d);
        d["rungs"]["7S"] = json!({"state": "not_run", "reason": "7s-not-built"});
    };
    assert_eq!(grade_of(PURE, "stock-ss-notrun", none).0, Grade::C);
    let failed = |d: &mut Value| {
        sets(d);
        d["rungs"]["7S"] = json!({"state": "fail", "counts": {"pass": 2, "total": 3}});
    };
    assert_eq!(grade_of(PURE, "stock-ss-fail", failed).0, Grade::D);
}

#[test]
fn a_7s_pass_must_observe_at_least_one_call_and_none_with_a_violation() {
    for counts in [(0, 0), (2, 3)] {
        let (g, rec) = grade_of(PURE, "stock-7s", |d| {
            d["functions"] = json!({"f": {"class": "stock_state"}});
            d["rungs"]["7S"] = pass(counts);
        });
        assert_eq!((g, state(&rec, "7").as_str()), (Grade::D, "missing"), "{counts:?}");
    }
    let (g, _) = grade_of(PURE, "stock-7s-nocounts", |d| {
        d["functions"] = json!({"f": {"class": "stock_state"}});
        d["rungs"]["7S"].as_object_mut().expect("rec").remove("counts");
    });
    assert_eq!(g, Grade::D);
}

#[test]
fn a_function_subject_overrides_the_file_and_a_bad_subject_is_refused() {
    // File says built, the function says stock: its 4S counts, and the built default for others stays.
    let (g, rec) = grade_of(PURE, "stock-override", |d| {
        d["subject"] = json!("built");
        d["functions"] = json!({"f": {"subject": "stock"}});
    });
    assert_eq!((g, rec["subject"].as_str()), (Grade::A, Some("stock")));
    let (g, rec) = grade_of(PURE, "stock-override2", |d| d["functions"] = json!({"f": {"subject": "built"}}));
    assert_eq!((g, rec["subject"].as_str()), (Grade::D, Some("built")), "a built subject has no 4 or 5 record here");
    assert!(load("built-bad", |d| d["subject"] = json!("vendor")).is_err());
    assert!(load("built-badfn", |d| d["functions"] = json!({"f": {"subject": "Stock"}})).is_err());
}

#[test]
fn mmio_stays_capped_at_b_for_a_stock_subject() {
    let mmio = "bg.movhi r3,0xa000\nbg.ori r3,r3,0x1000\nbn.sw 0x4(r3),r4\nbt.jr r9";
    let (g, rec) = grade_of(mmio, "stock-mmio", |_| {});
    assert_eq!((g, rec["caps"].clone()), (Grade::B, json!(["mmio-no-model-evidence"])));
}
