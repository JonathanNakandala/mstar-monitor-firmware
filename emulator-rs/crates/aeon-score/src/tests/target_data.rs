//! The data the scorer reads from the target layers: the SPR list against the Rust executor's table, the windows.

use aeon_target::{Effect, TargetSet};
use emu_aeon_exec::SPR_TABLE;

use super::{dell, root};

#[test]
fn every_spr_of_the_rust_executor_is_listed_and_nothing_else() {
    let ctx = dell();
    let mut listed: Vec<u32> = ctx.sprs.iter().map(|s| s.number).collect();
    let mut table: Vec<u32> = SPR_TABLE.iter().map(|(n, _)| u32::from(*n)).collect();
    listed.sort_unstable();
    table.sort_unstable();
    assert_eq!(listed, table);
}

#[test]
fn eear_esr_and_sr_follow_the_vendor_simulator_numbering() {
    let ctx = dell();
    let by = |n: u32| ctx.sprs.iter().find(|s| s.number == n).map(|s| (s.name.as_str(), s.read, s.write));
    assert_eq!(by(0x30), Some(("EEAR", Effect::Pure, Effect::SideEffect)));
    assert_eq!(by(0x40), Some(("ESR", Effect::Pure, Effect::SideEffect)));
    assert_eq!(by(0x11).map(|s| s.0), Some("SR"));
    assert_eq!(by(0x2808), Some(("MUL_HIGH", Effect::Pure, Effect::Unknown)));
}

#[test]
fn only_a_few_sprs_are_read_pure() {
    let ctx = dell();
    let pure: Vec<&str> = ctx.sprs.iter().filter(|s| !s.read.is_side_effect()).map(|s| s.name.as_str()).collect();
    assert_eq!(pure, ["SR", "EPCR", "EEAR", "ESR", "MUL_HIGH"]);
}

#[test]
fn every_board_resolves_and_has_the_register_space_window() {
    let set = TargetSet::open(root());
    for id in set.board_ids().expect("boards") {
        let t = set.resolve(&id, None).expect("resolves");
        let w = t.mmio_windows();
        let space = w.iter().find(|w| w.id == "register-space").expect("register-space");
        assert_eq!(
            (space.base, space.size.known().copied(), space.upper_bound),
            (0xa000_0000, None, Some(0xb000_0000))
        );
        assert!(space.contains(0xa0f0_1000) && !space.contains(0xb000_0000), "{id}");
    }
}

#[test]
fn a_window_of_unknown_size_never_grows_by_a_guess() {
    let t = TargetSet::open(root()).resolve("dell-up2718q", None).expect("dell");
    let w = t.mmio_windows();
    let timer = w.iter().find(|w| w.id == "delay-timer").expect("delay-timer");
    assert!(timer.size.is_unknown() && timer.contains(0xa000_5840) && !timer.contains(0xa000_5841));
    assert!(w.iter().all(|w| !w.size.is_unknown() || w.id == "register-space" || w.upper_bound.is_none()));
}

#[test]
fn board_windows_come_from_the_board_profile_devices() {
    let t = TargetSet::open(root()).resolve("lg-27gl850", None).expect("lg");
    let dram = t.mmio_windows().into_iter().find(|w| w.id == "dram-controller").expect("dram");
    assert_eq!(dram.base, 0xa020_2400, "the MST9U5 board's controller is not at the MST9U4 address");
}
