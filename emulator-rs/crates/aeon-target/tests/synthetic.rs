//! A synthetic second board proves nothing is hard-coded; malformed data is rejected.
#![cfg(compiler_data)]
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::doc_markdown)]

mod common;

use aeon_confidence::Tier;
use aeon_target::{Evidence, Known, TargetSet};
use common::Fixture;

const OWN_MAP: &str = r#"{
 "schema": "aeon.target.board/1", "id": "acme-x1", "profile": "emulator-rs/data/boards/acme-x1.json",
 "core": "aeon-r2", "soc": "mst9u4", "abi": "aeon-r2-align8",
 "memory_map": {"status": "inferred", "regions": [
   {"id": "flash-image", "kind": "flash", "base": 0, "size": null, "size_from_profile": "flash.size", "tag": "I"},
   {"id": "slot", "kind": "slot", "base": "0x400000", "size": "0x8000", "tag": "I"}]},
 "link": {"status": "inferred", "template": "flat-blob-fixed-address/1", "load_region": "slot"},
 "confidence": {"evidence": "none"}
}"#;

fn synthetic() -> (Fixture, TargetSet) {
    let fx = Fixture::new();
    fx.profile("acme-x1", "MST9U4", 8 * 1024 * 1024);
    fx.board("acme-x1", OWN_MAP);
    let set = TargetSet::open(&fx.root);
    (fx, set)
}

#[test]
fn second_board_loads_from_data_alone() {
    let (_fx, set) = synthetic();
    assert_eq!(set.board_ids().unwrap(), ["acme-x1", "dell-up2718q"]);
    let t = set.resolve("acme-x1", Some("aeon-r2")).unwrap();
    assert_eq!(t.abi.known().unwrap().id, "aeon-r2-align8");
    assert_eq!(t.flash_size, Known::Known(8 * 1024 * 1024));
    assert_eq!(t.region("flash-image").unwrap().size, Known::Known(8 * 1024 * 1024));
    assert_eq!(t.region("slot").unwrap().base, Known::Known(0x40_0000));
    assert_eq!(t.board.link.load_region.known().map(String::as_str), Some("slot"));
    // No evidence: capped at T1, and no Dell tier leaks through.
    assert_eq!(t.tier_source.mode, Evidence::None);
    let conf = t.confidence().unwrap();
    assert!(conf.forms().all(|f| t.tier_source.tier_of(&conf, &f.mnemonic) >= Tier::T1));
    assert!(!t.warnings().is_empty());
}

#[test]
fn inheriting_board_is_flagged_and_capped() {
    let (fx, set) = synthetic();
    fx.profile("acme-x2", "MST9U4", 1 << 24);
    fx.board(
        "acme-x2",
        r#"{"schema": "aeon.target.board/1", "id": "acme-x2", "profile": "emulator-rs/data/boards/acme-x2.json",
      "core": "aeon-r2", "soc": "mst9u4",
      "inherits": {"board": "dell-up2718q", "groups": ["abi", "memory_map"], "state": "inherited-unverified"},
      "confidence": {"evidence": "inherited", "inherit_from": "dell-up2718q"}}"#,
    );
    let t = set.resolve("acme-x2", None).unwrap();
    assert_eq!(t.abi.known().unwrap().id, "aeon-r2-stock");
    assert_eq!(t.inherited.len(), 2);
    assert_eq!(t.tier_source.max_tier, Tier::T1);
    assert_eq!(t.region("flash-image").unwrap().size, Known::Known(1 << 24));
}

fn rejects(patch: impl Fn(&str) -> String, needle: &str) {
    let (fx, set) = synthetic();
    fx.board("acme-x1", &patch(OWN_MAP));
    let e = set.resolve("acme-x1", None).err().unwrap_or_else(|| panic!("`{needle}` case was accepted"));
    assert!(e.0.contains(needle), "wanted `{needle}` in `{e}`");
}

#[test]
fn malformed_boards_are_rejected() {
    rejects(|s| s.replace("aeon.target.board/1", "aeon.target.board/9"), "wrong schema");
    rejects(|s| s.replace("\"id\": \"acme-x1\"", "\"id\": \"other\""), "does not match the file name");
    rejects(|s| s.replace("\"core\": \"aeon-r2\"", "\"core\": \"aeon-r2\", \"extra\": 1"), "unknown key `extra`");
    rejects(|s| s.replace("aeon-r2-align8", "aeon-r2-nope"), "unknown abi variant");
    rejects(|s| s.replace("\"mst9u4\"", "\"mst9u5\""), "profile soc");
    rejects(|s| s.replace("\"0x8000\"", "\"8000\""), "bad address");
    rejects(|s| s.replace("\"tag\": \"I\"},\n   {", "\"tag\": \"Z\"},\n   {"), "bad tag");
    rejects(|s| s.replace("\"kind\": \"slot\"", "\"kind\": \"cheese\""), "bad region kind");
    rejects(|s| s.replace("\"evidence\": \"none\"", "\"evidence\": \"inherited\""), "inherit_from is missing");
    rejects(|_| "[]".to_owned(), "not an object");
    rejects(|_| "{not json".to_owned(), "acme-x1.json");
}

#[test]
fn own_evidence_without_rows_fails_only_when_confidence_is_loaded() {
    let (fx, set) = synthetic();
    fx.board("acme-x1", &OWN_MAP.replace("\"evidence\": \"none\"", "\"evidence\": \"own\""));
    let t = set.resolve("acme-x1", None).unwrap();
    assert!(t.confidence().is_err());
}

#[test]
fn inheritance_conflicts_and_bad_ids_are_rejected() {
    let (fx, set) = synthetic();
    fx.profile("acme-x2", "MST9U4", 1 << 24);
    let both = r#"{"schema": "aeon.target.board/1", "id": "acme-x2", "profile": "emulator-rs/data/boards/acme-x2.json",
      "core": "aeon-r2", "soc": "mst9u4", "abi": "aeon-r2-stock",
      "inherits": {"board": "dell-up2718q", "groups": ["abi"], "state": "inherited-unverified"}}"#;
    fx.board("acme-x2", both);
    assert!(set.resolve("acme-x2", None).unwrap_err().0.contains("both inherited and defined"));
    fx.board("acme-x2", &both.replace("inherited-unverified", "verified").replace("\"abi\": \"aeon-r2-stock\",", ""));
    assert!(set.resolve("acme-x2", None).unwrap_err().0.contains("inherited-unverified"));
    assert!(set.resolve("../etc/passwd", None).is_err());
    assert!(set.resolve("missing-board", None).is_err());
}

#[test]
#[allow(clippy::too_many_lines)] // a flat table of malformed-input cases
fn malformed_core_and_soc_are_rejected() {
    for (path, from, to, needle) in [
        ("compiler/targets/cores/aeon-r2.json", "\"kind\": \"aeon\"", "\"kind\": \"vliw\"", "unknown kind"),
        (
            "compiler/targets/cores/aeon-r2.json",
            "\"insn_lengths\": [2, 3, 4]",
            "\"insn_lengths\": [2, 0]",
            "insn_lengths",
        ),
        (
            "compiler/targets/socs/mst9u4.json",
            "\"state\": \"present\", \"tag\": \"I\", \"evidence\": \"stock images are built with hardware multiply and divide flags (inferred from a vendor makefile)\"",
            "\"state\": \"absent\", \"tag\": \"I\"",
            "absent without evidence",
        ),
        (
            "compiler/targets/cores/aeon-r2.json",
            "\"narrow_args\": \"caller-extends\"",
            "\"narrow_args\": \"sometimes\"",
            "bad `narrow_args`",
        ),
        (
            "compiler/targets/cores/aeon-r2.json",
            "\"max_function_bytes\": 30000,",
            "\"max_function_bytes\": 30000, \"surprise\": 1,",
            "unknown key `surprise`",
        ),
        ("compiler/targets/socs/mst9u4.json", "\"core\": \"aeon-r2\"", "\"core\": \"aeon-r9\"", "is built on core"),
        (
            "compiler/targets/socs/mst9u4.json",
            "\"cross_soc_max_tier\": \"T1\"",
            "\"cross_soc_max_tier\": \"T9\"",
            "bad tier",
        ),
        ("compiler/targets/cores/aeon-r2.json", "\"number\": \"0x40\"", "\"number\": \"0x30\"", "listed twice"),
        (
            "compiler/targets/cores/aeon-r2.json",
            "\"read\": \"pure\", \"write\": \"unknown\", \"tag\": \"C\"",
            "\"read\": \"pure\", \"write\": \"maybe\", \"tag\": \"C\"",
            "bad SPR effect",
        ),
        (
            "compiler/targets/socs/mst9u4.json",
            "\"upper_bound\": \"0xb0000000\"",
            "\"upper_bound\": \"0x1000\"",
            "upper_bound is not above base",
        ),
    ] {
        let fx = Fixture::new();
        let file = fx.root.join(path);
        let text = std::fs::read_to_string(&file).unwrap();
        assert!(text.contains(from), "{from}");
        std::fs::write(&file, text.replace(from, to)).unwrap();
        let e = TargetSet::open(&fx.root).resolve("dell-up2718q", None).unwrap_err();
        assert!(e.0.contains(needle), "wanted `{needle}` in `{e}`");
    }
}

#[test]
fn profile_id_mismatch_is_rejected() {
    let (fx, set) = synthetic();
    fx.profile("someone-else", "MST9U4", 1);
    fx.write("emulator-rs/data/boards/acme-x1.json", r#"{"schema":"emu.board/1","id":"someone-else","soc":"MST9U4"}"#);
    assert!(set.resolve("acme-x1", None).unwrap_err().0.contains("profile id"));
}

#[test]
fn mmio_windows_of_soc_and_board_are_joined_and_unknown_size_stays_unknown() {
    let (fx, set) = synthetic();
    let with = OWN_MAP.replace(
        "\"confidence\"",
        "\"mmio_windows\": [{\"id\": \"dev\", \"base\": \"0xa0001000\", \"size\": null, \"tag\": \"U\", \"evidence\": \"test\"}], \"confidence\"",
    );
    fx.board("acme-x1", &with);
    let t = set.resolve("acme-x1", None).unwrap();
    let w = t.mmio_windows();
    assert_eq!(w.first().map(|w| w.id.as_str()), Some("register-space"));
    let dev = w.last().unwrap();
    assert_eq!(
        (dev.id.as_str(), dev.size.is_unknown(), dev.contains(0xa000_1000), dev.contains(0xa000_1001)),
        ("dev", true, true, false)
    );
    assert!(dev.origin.starts_with("board"));
    fx.board("acme-x1", &with.replace("\"evidence\": \"test\"", "\"evidence\": \"\""));
    assert!(set.resolve("acme-x1", None).unwrap_err().0.contains("empty evidence"));
}

#[test]
fn the_core_spr_list_loads_and_an_unlisted_spr_is_absent() {
    let (_fx, set) = synthetic();
    let t = set.resolve("acme-x1", None).unwrap();
    let sprs = t.core.sprs.known().unwrap();
    assert!(sprs.iter().any(|s| s.number == 0x2808 && !s.read.is_side_effect() && s.write.is_side_effect()));
    assert!(sprs.iter().all(|s| s.number != 0x7777));
}
