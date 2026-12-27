//! A boot restored from the snapshot cache is bit-identical to a real boot, at several points and after further
//! running, on the Dell UP2718Q and a sibling (KTC M27P20P). "Identical" is the whole snapshot (CPU, SRAM, every DRAM
//! page ever written, register latch, DMA log, milestones, EEPROM) byte for byte, the full state digest, and the same
//! snapshot again after 3 M more instructions and 200 virtual ticks of a session. Images come from the git-ignored
//! dumps and library; each test skips with a message when one is absent. The cache lives in a private temporary
//! directory, never the repository's.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::stock_image;
use emu_machine::cache::{BootTarget, Cache, Source};
use emu_machine::{Board, Machine, Phase, Session, embedded};
use emu_testkit::repo_file;
use std::path::PathBuf;

fn temp_cache(name: &str) -> (Cache, PathBuf) {
    let dir = std::env::temp_dir().join(format!("emu-snap1-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    (Cache::at(&dir, 1 << 32), dir)
}

fn library_image(dir: &str, fragment: &str) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{dir}"))?;
    let path = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .find(|p| p.extension().is_some_and(|x| x == "bin") && p.to_string_lossy().contains(fragment));
    if path.is_none() {
        eprintln!("skip: no {dir} image");
    }
    emu_core::dump::read(path?).ok()
}

fn ktc_image() -> Option<Vec<u8>> {
    library_image("ktc-m27p20p", "M2720")
}

/// The reference: a machine built directly and run to the target, no cache involved.
fn fresh(image: &[u8], board: &Board, target: &BootTarget) -> Machine {
    let mut m = Machine::from_board(image, board.clone()).unwrap();
    match target {
        BootTarget::Phase(p) => drop(m.run_to_phase(*p).unwrap()),
        BootTarget::MainLoop { limit } => {
            let at = m.main_loop().unwrap();
            m.run_until(&[at], *limit).unwrap();
        }
        BootTarget::Steps(n) => m.step(*n).unwrap(),
        BootTarget::Pc { stops, limit } => drop(m.run_until(stops, *limit).unwrap()),
    }
    m
}

/// Real boot, cached boot (writes), restored boot (reads): identical now and after the same further running. With
/// `strict` the second call must be a restore; without it a boot the cache refused (`Source::Uncached`, see
/// `docs/snapshot_cache.md`) is accepted, but whatever the cache hands out must still equal the real boot.
fn check(image: &[u8], board: &Board, target: &BootTarget, tag: &str, session: bool, strict: bool) -> Source {
    let (cache, dir) = temp_cache(tag);
    let mut reference = fresh(image, board, target);
    let written = cache.boot(image, board, target).unwrap();
    let mut restored = cache.boot(image, board, target).unwrap();
    if strict {
        assert_eq!(written.source, Source::Booted, "{tag}: first call boots");
        assert_eq!(restored.source, Source::Restored, "{tag}: second call restores");
    }
    let expected = reference.snapshot();
    assert_eq!(written.machine.snapshot(), expected, "{tag}: the boot that wrote the cache");
    assert_eq!(restored.machine.snapshot(), expected, "{tag}: restored snapshot");
    assert_eq!(restored.machine.state_fields(), reference.state_fields(), "{tag}: full state digest incl. DRAM");
    assert_eq!(
        (restored.machine.cpu.pc, restored.machine.cpu.icount, restored.machine.phase()),
        (reference.cpu.pc, reference.cpu.icount, reference.phase())
    );
    reference.step(3_000_000).unwrap();
    restored.machine.step(3_000_000).unwrap();
    assert_eq!(restored.machine.snapshot(), reference.snapshot(), "{tag}: after 3 M more instructions");
    assert_eq!(restored.machine.state_fields(), reference.state_fields(), "{tag}: digest after 3 M more");
    if session {
        let (mut a, mut b) =
            (Session::attach(&mut reference, true).unwrap(), Session::attach(&mut restored.machine, true).unwrap());
        assert_eq!(a.run(&mut reference, 200).unwrap(), b.run(&mut restored.machine, 200).unwrap());
        assert_eq!((a.passes, a.module_calls()), (b.passes, b.module_calls()), "{tag}: session");
        assert_eq!(restored.machine.snapshot(), reference.snapshot(), "{tag}: after 200 session ticks");
    }
    let _ = std::fs::remove_dir_all(dir);
    restored.source
}

fn assert_identical(image: &[u8], board: &str, target: &BootTarget, tag: &str, session: bool) {
    check(image, &embedded(board).unwrap(), target, tag, session, true);
}

#[test]
fn dell_application_entry_restores_identically() {
    let Some(image) = stock_image() else { return };
    assert_identical(&image, "dell-up2718q", &BootTarget::Phase(Phase::App), "dell-app", false);
}

#[test]
fn dell_main_loop_restores_identically_and_a_session_runs_the_same() {
    let Some(image) = stock_image() else { return };
    assert_identical(&image, "dell-up2718q", &BootTarget::MAIN_LOOP, "dell-main", true);
}

#[test]
fn ktc_boot_points_restore_identically() {
    let Some(image) = ktc_image() else { return };
    assert_identical(&image, "ktc-m27p20p", &BootTarget::Phase(Phase::Prefix), "ktc-prefix", false);
    assert_identical(&image, "ktc-m27p20p", &BootTarget::Steps(30_000_000), "ktc-steps", false);
    assert_identical(&image, "ktc-m27p20p", &BootTarget::MAIN_LOOP, "ktc-main", true);
}

#[test]
fn one_run_to_the_application_entry_equals_stopping_at_each_phase_on_the_way() {
    let Some(image) = ktc_image() else { return };
    let mut stepwise = Machine::from_board(&image, embedded("ktc-m27p20p").unwrap()).unwrap();
    for phase in [Phase::Stage2, Phase::Prefix, Phase::App] {
        stepwise.run_to_phase(phase).unwrap();
    }
    let direct = fresh(&image, &embedded("ktc-m27p20p").unwrap(), &BootTarget::Phase(Phase::App));
    assert_eq!(stepwise.snapshot(), direct.snapshot());
    assert_eq!(stepwise.milestones(), direct.milestones());
}

#[test]
fn another_image_or_target_is_not_served_from_a_cached_boot() {
    let Some(mut image) = ktc_image() else { return };
    let (cache, dir) = temp_cache("keys");
    let board = embedded("ktc-m27p20p").unwrap();
    let target = BootTarget::Steps(1_000_000);
    assert_eq!(cache.boot(&image, &board, &target).unwrap().source, Source::Booted);
    assert_eq!(cache.boot(&image, &board, &BootTarget::Steps(1_000_001)).unwrap().source, Source::Booted);
    let last = image.len() - 1;
    image[last] ^= 0x01; // the last flash byte, never executed in 1 M instructions
    assert_eq!(cache.boot(&image, &board, &target).unwrap().source, Source::Booted, "one image byte is a new key");
    assert_eq!(cache.boot(&image, &board, &target).unwrap().source, Source::Restored);
    let _ = std::fs::remove_dir_all(dir);
}

#[test]
#[ignore = "boots 200 million instructions on two boards, three times each (about 1 minute in the ci profile)"]
fn the_200_million_step_boots_of_the_siblings_restore_identically_with_and_without_the_peer() {
    // The PM link footer used to carry an all-zero XDATA image, so with the peer attached (the default) the canary
    // refused these keys. Now the cache accepts them: real boot, boot that wrote the cache and restored boot are equal in
    // snapshot bytes and digest, and after 3 M more instructions and 200 session ticks.
    for (dir, fragment, id) in
        [("ktc-m27p20p", "M2720", "ktc-m27p20p"), ("cooler-master-gp27u", "gp27u_1.45", "cooler-master-gp27u")]
    {
        let Some(image) = library_image(dir, fragment) else { continue };
        let target = BootTarget::Steps(200_000_000);
        let off = embedded(id).unwrap().without_pm_peer();
        assert_eq!(check(&image, &off, &target, &format!("{id}-200m-off"), false, true), Source::Restored, "{id}");
        let on = embedded(id).unwrap();
        assert!(Machine::from_board(&image, on.clone()).unwrap().pm_status().is_some(), "{id}: peer attached");
        assert_eq!(check(&image, &on, &target, &format!("{id}-200m-on"), true, true), Source::Restored, "{id}");
    }
}
