//! `emu bare --abi-check` (one passing fixture and one per violation kind) and `emu bare --vectors` (one process, many
//! vectors, state put back between them). The fixtures are our own `.s` files under `fixtures/bare/`.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{code, emu, scratch, stdout};
use serde_json::Value;
use std::path::PathBuf;

fn fixture(name: &str) -> String {
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/bare").join(name);
    p.to_str().unwrap().to_owned()
}

fn abi(name: &str, extra: &[&str]) -> (Value, i32) {
    let mut a = vec!["bare", "--json", "--abi-check"];
    a.extend_from_slice(extra);
    let f = fixture(&format!("{name}.bin"));
    a.push(&f);
    let o = emu(&a);
    (serde_json::from_str(&stdout(&o)).unwrap_or_else(|e| panic!("{e}: {}", stdout(&o))), code(&o))
}

fn kinds(v: &Value) -> Vec<String> {
    v["abi"]["violations"].as_array().unwrap().iter().map(|x| x["kind"].as_str().unwrap().to_owned()).collect()
}

#[test]
fn a_conforming_function_passes_and_its_arguments_are_traced() {
    let (v, status) = abi("abi_ok", &["--arg", "r3=1", "--arg", "r4=2"]);
    assert_eq!(status, 0);
    assert_eq!(kinds(&v), Vec::<String>::new());
    let a = &v["abi"];
    assert_eq!((a["calls"].as_u64(), a["returns"].as_u64(), a["open_calls"].as_u64()), (Some(1), Some(1), Some(0)));
    let regs: Vec<&str> = a["call_records"][0]["registers_read_before_written"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["register"].as_str().unwrap())
        .collect();
    assert_eq!(regs, ["r3", "r4"]);
    let words = a["call_records"][0]["stack_words_read_before_written"].as_array().unwrap();
    assert_eq!((words.len(), words[0]["word"].as_u64(), words[0]["offset"].as_u64()), (1, Some(0), Some(0)));
    assert_eq!(a["argument_use"]["registers"]["r3"], 1);
}

#[test]
fn each_violation_kind_is_reported_with_pc_icount_and_a_nonzero_exit() {
    let cases = [
        ("abi_callee_saved", "callee-saved-not-restored", "r12", 2),
        ("abi_r9", "r9-not-restored", "r9", 5),
        ("abi_sp_not_restored", "sp-not-restored", "r1", 2),
        ("abi_sp_misaligned", "sp-misaligned", "r1", 1),
        ("abi_r0", "r0-nonzero", "r0", 1),
        ("abi_r2", "r2-read-before-write", "r2", 1),
        ("abi_r2_call", "r2-read-before-write", "r2", 5),
    ];
    for (name, kind, reg, icount) in cases {
        let (v, status) = abi(name, &[]);
        assert_eq!(status, 5, "{name}");
        assert_eq!(kinds(&v), [kind], "{name}");
        let x = &v["abi"]["violations"][0];
        assert_eq!((x["register"].as_str(), x["icount"].as_u64()), (Some(reg), Some(icount)), "{name}");
        assert!(x["pc"].as_u64().unwrap() >= 0x0053_4000, "{name}");
        assert_eq!(v["end"]["status"], 0, "the run itself ended normally: {name}");
        assert_eq!(v["abi"]["status"], 5);
    }
}

#[test]
fn without_the_flag_nothing_changes() {
    let f = fixture("abi_r2.bin");
    let o = emu(&["bare", "--json", &f]);
    let v: Value = serde_json::from_str(&stdout(&o)).unwrap();
    assert_eq!((code(&o), v.get("abi").is_none(), v["schema"].as_str()), (0, true, Some("emu.bare/1")));
}

#[test]
fn the_function_can_be_named_by_address() {
    let (v, status) = abi("abi_r2", &["--abi-fn", "0x534000"]);
    assert_eq!((status, kinds(&v)), (5, vec!["r2-read-before-write".to_owned()]));
    let f = fixture("abi_r2.bin");
    let o = emu(&["bare", "--abi-check", "--abi-fn", "nosuch", &f]);
    assert_eq!(code(&o), 2);
}

fn batch(program: &str, doc: &str, extra: &[&str]) -> (Value, i32) {
    // One folder per call: tests of this file run on threads of one process and must not share `v.json`.
    static NEXT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
    let dir = scratch(&format!("rig_vectors_{}", NEXT.fetch_add(1, std::sync::atomic::Ordering::Relaxed)));
    let path = dir.join("v.json");
    std::fs::write(&path, doc).unwrap();
    let f = fixture(program);
    let mut a = vec!["bare", &f, "--vectors", path.to_str().unwrap()];
    a.extend_from_slice(extra);
    let o = emu(&a);
    (serde_json::from_str(&stdout(&o)).unwrap_or_else(|e| panic!("{e}: {}", stdout(&o))), code(&o))
}

#[test]
fn vectors_run_in_one_process_and_do_not_see_each_other() {
    let doc = r#"{"schema":"emu.vectors/1","read":[{"addr":"0x600000","len":4}],"vectors":[
        {"id":"store","args":{"r3":"0x1234","r4":"0x600000"}},
        {"id":"fresh","args":{"r3":0,"r4":"0x600000"}},
        {"id":"preload","args":{"r3":0,"r4":"0x600000"},"memory":[{"addr":"0x600000","hex":"efbeadde"}]},
        {"id":"fresh again","args":{"r3":0,"r4":"0x600000"}}]}"#;
    let (v, status) = batch("vec_mem.bin", doc, &[]);
    assert_eq!(status, 0);
    assert_eq!(v["schema"], "emu.bare.vectors/1");
    let r3: Vec<u64> = v["vectors"].as_array().unwrap().iter().map(|x| x["r3"].as_u64().unwrap()).collect();
    assert_eq!(r3, [0x5a5a_5a5a, 0x5a5a_5a5a, 0xdead_beef, 0x5a5a_5a5a]);
    let reads: Vec<&str> =
        v["vectors"].as_array().unwrap().iter().map(|x| x["reads"][0]["hex"].as_str().unwrap()).collect();
    assert_eq!(reads, ["34120000", "5a5a5a5a", "efbeadde", "5a5a5a5a"]);
    assert_eq!(v["summary"]["by_reason"]["park"], 4);
    assert_eq!(v["summary"]["machine_rebuilds"], 0);
}

#[test]
fn a_vector_gives_what_a_fresh_process_gives() {
    let (v, _) = batch(
        "vec_mem.bin",
        r#"{"schema":"emu.vectors/1","vectors":[
        {"args":{"r3":9,"r4":"0x600000"}},{"args":{"r3":0,"r4":"0x600000"}}]}"#,
        &["--all-registers"],
    );
    let f = fixture("vec_mem.bin");
    let o = emu(&["bare", &f, "--json", "--arg", "r3=0", "--arg", "r4=0x600000"]);
    let fresh: Value = serde_json::from_str(&stdout(&o)).unwrap();
    let second = &v["vectors"][1];
    assert_eq!(second["registers"], fresh["registers"]);
    assert_eq!(
        (second["instructions"].clone(), second["pc"].clone()),
        (fresh["instructions"].clone(), fresh["pc"].clone())
    );
}

#[test]
fn stack_words_budgets_exit_codes_and_the_status_of_the_worst_vector() {
    // exitarg writes r3 to the exit port; spin never ends
    let (v, status) = batch(
        "exitarg.bin",
        r#"{"schema":"emu.vectors/1","max_insns":50,"vectors":[
        {"args":{"r3":0}},{"args":{"r3":7}},{"args":{"r3":0}}]}"#,
        &[],
    );
    let codes: Vec<Value> = v["vectors"].as_array().unwrap().iter().map(|x| x["exit_code"].clone()).collect();
    assert_eq!(codes, [0, 7, 0], "the exit port is cleared between vectors");
    assert_eq!(status, 4);
    let (v, status) = batch("spin.bin", r#"{"schema":"emu.vectors/1","vectors":[{"max_insns":10}]}"#, &[]);
    assert_eq!(
        (status, v["vectors"][0]["instructions"].as_u64(), v["vectors"][0]["end"]["reason"].as_str()),
        (3, Some(10), Some("max-insns"))
    );
}

#[test]
fn the_stack_words_of_a_vector_are_stored_from_sp_and_the_abi_trace_sees_them() {
    let doc = r#"{"schema":"emu.vectors/1","vectors":[{"args":{"r3":1,"r4":2},"stack":[10]},{"args":{"r3":1,"r4":2},"stack":[20]}]}"#;
    let (v, status) = batch("abi_ok.bin", doc, &["--abi-check"]);
    assert_eq!(status, 0);
    // (1 + 2 + stack + 7) = r10; the helper adds 1, then r3 = r3 + r10
    let r3: Vec<u64> = v["vectors"].as_array().unwrap().iter().map(|x| x["r3"].as_u64().unwrap()).collect();
    assert_eq!(r3, [(1 + 2 + 10 + 7 + 1) + (1 + 2 + 10 + 7), (1 + 2 + 20 + 7 + 1) + (1 + 2 + 20 + 7)]);
    assert_eq!(v["vectors"][0]["abi"]["call_records"][0]["stack_words_read_before_written"][0]["word"], 0);
}

#[test]
fn tsv_vectors_and_bad_files() {
    let (v, status) = batch("vec_mem.bin", "# emu.vectors/1\nid\tr3\tr4\nx\t0\t0x600000\n", &[]);
    assert_eq!((status, v["vectors"][0]["r3"].as_u64()), (0, Some(0x5a5a_5a5a)));
    let dir = scratch("rig_bad");
    let path = dir.join("v.json");
    std::fs::write(&path, "{\"schema\":\"emu.vectors/9\",\"vectors\":[]}").unwrap();
    let f = fixture("vec_mem.bin");
    assert_eq!(code(&emu(&["bare", &f, "--vectors", path.to_str().unwrap()])), 2);
}
