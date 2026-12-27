//! The real boards (the monitor boards and the synthetic `bare-aeon` and `aeon-r2-generic`) load; the Dell is fully described; others are inherited-unverified and capped.
#![cfg(compiler_data)]
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::doc_markdown)]

mod common;

use aeon_target::{Evidence, FeatureState, Known, TargetSet};

fn set() -> TargetSet {
    TargetSet::open(common::repo_root())
}

#[test]
fn all_boards_load() {
    let ids = set().board_ids().unwrap();
    assert_eq!(ids.len(), 15, "{ids:?}");
    for id in ids {
        let t = set().resolve(&id, None).unwrap_or_else(|e| panic!("{id}: {e}"));
        assert_eq!(t.board.id, id);
        assert_eq!(t.profile_sha256.len(), 64);
        assert!(!t.flash_size.is_unknown(), "{id}");
    }
}

#[test]
fn dell_is_fully_described() {
    let t = set().resolve("dell-up2718q", Some("aeon-r2")).unwrap();
    assert_eq!(t.core.kind, "aeon");
    assert_eq!(t.soc.id, "mst9u4");
    let abi = t.abi.known().unwrap();
    assert_eq!(abi.id, "aeon-r2-stock");
    assert_eq!(abi.link_register, "r9");
    assert_eq!(abi.frame_alignment, (8, 4));
    assert_eq!(abi.args, ["r3", "r4", "r5", "r6", "r7", "r8"]);
    let cg = abi.codegen.as_ref().unwrap();
    assert_eq!((cg.stack_alignment, cg.max_function_bytes), (4, 30000));
    assert_eq!((cg.narrow_args.as_str(), cg.narrow_results.as_str()), ("caller-extends", "callee-extends"));
    assert_eq!(t.features["hard_mul"].state, FeatureState::Present);
    assert_eq!(t.features["fpu"].state, FeatureState::Unknown);
    assert_eq!(t.flash_size, Known::Known(16 * 1024 * 1024));
    let flash = t.region("flash-image").unwrap();
    assert_eq!(flash.size, Known::Known(16 * 1024 * 1024));
    assert_eq!(t.region("feature").unwrap().base, Known::Known(0x0053_4000));
    assert!(t.region("stack").unwrap().base.is_unknown());
    assert!(t.region("nope").is_err());
    assert!(t.board.link.relocation_whitelist.is_unknown());
    assert!(t.inherited.is_empty());
    assert!(t.warnings().is_empty());
    assert_eq!(t.tier_source.mode, Evidence::Own);
}

#[test]
fn wrong_core_is_refused() {
    let e = set().resolve("dell-up2718q", Some("aeon-r3")).unwrap_err();
    assert!(e.0.contains("does not match"), "{e}");
}

#[test]
fn dell_tiers_and_option_gate() {
    let t = set().resolve("dell-up2718q", None).unwrap();
    let conf = t.confidence().unwrap();
    let ts = &t.tier_source;
    // Some executed form is T0 on the Dell; an option-gated form carries its gate.
    let t0 = conf.forms().find(|f| ts.tier_of(&conf, &f.mnemonic) == aeon_confidence::Tier::T0);
    assert!(t0.is_some());
    assert_eq!(ts.option_gate(&conf, "bg.abs"), Some("-mm"));
}

#[test]
fn other_boards_are_inherited_and_capped_at_t1() {
    let t = set().resolve("samsung-odyssey-g5", None).unwrap();
    assert_eq!(t.tier_source.mode, Evidence::Inherited);
    assert_eq!(t.tier_source.max_tier, aeon_confidence::Tier::T1);
    assert_eq!(t.inherited.get("memory_map").map(String::as_str), Some("dell-up2718q"));
    assert!(t.warnings().iter().any(|w| w.contains("inherited from dell-up2718q (unverified)")));
    assert!(t.warnings().iter().any(|w| w.contains("capped at T1")));
    let conf = t.confidence().unwrap();
    for f in conf.forms() {
        assert!(t.tier_source.tier_of(&conf, &f.mnemonic) >= aeon_confidence::Tier::T1, "{}", f.mnemonic);
    }
    // At least one form is T0 on the Dell and exactly T1 here.
    let dell = set().resolve("dell-up2718q", None).unwrap();
    assert!(conf.forms().any(|f| dell.tier_source.tier_of(&conf, &f.mnemonic) == aeon_confidence::Tier::T0
        && t.tier_source.tier_of(&conf, &f.mnemonic) == aeon_confidence::Tier::T1));
}

#[test]
fn different_soc_is_unknown_not_default() {
    let t = set().resolve("lg-27gl850", None).unwrap();
    assert_eq!(t.soc.id, "mst9u5");
    assert_eq!(t.abi.known().unwrap().id, "aeon-r2-stock", "the convention is known, and nothing else follows from it");
    assert!(t.memory_map.is_unknown());
    assert!(t.region("feature").is_err());
    assert_eq!(t.features["hard_mul"].state, FeatureState::Unknown);
    assert_eq!(t.tier_source.mode, Evidence::None);
    assert!(t.tier_source.max_tier >= aeon_confidence::Tier::T1);
}

#[test]
fn generic_board_reads_its_addresses_from_the_profile() {
    let t = set().resolve("aeon-r2-generic", None).unwrap();
    assert_eq!(t.region("program").unwrap().base, Known::Known(0x0020_1000));
    assert_eq!(t.region("ram").unwrap().size, Known::Known(0x0060_0000));
    let stack = t.region("stack").unwrap();
    assert_eq!((&stack.base, &stack.size), (&Known::Known(0x007f_4000), &Known::Known(0xc000)));
    assert_eq!(t.region("console-port").unwrap().base, Known::Known(0xa0ff_0000));
    assert_eq!(t.region("exit-port").unwrap().base, Known::Known(0xa0ff_0004));
}

/// `instructions: common` lets the compiler use a form; it is no evidence that the form ran, so it never scores T0.
#[test]
fn common_instructions_are_not_a_tier() {
    let t = set().resolve("aeon-r2-generic", None).unwrap();
    assert_eq!(t.board.instructions, Known::Known("common".to_owned()));
    let conf = t.confidence().unwrap();
    assert!(conf.forms().all(|f| t.tier_source.tier_of(&conf, &f.mnemonic) >= aeon_confidence::Tier::T1));
}
