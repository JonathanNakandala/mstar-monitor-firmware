//! The sibling profiles (Samsung G5, LG 28MQ780, Dough, HP U28) after the discovery runs.
//!
//! Default tier: the profiles load, the sidecar rows carry a grade and a note (grade U rows never upgraded), the
//! Samsung `main_loop` is set (one address for both builds), nothing else was guessed (no `pm_peer` on Samsung, LG, HP; no hook or event on
//! Dough, HP). Ignored tier (needs the git-ignored firmware library, skips when an image is absent): each image boots
//! 400M instructions (HP 100M) with no unknown register, and both Samsung builds reach their main loop and run a session.
//! Tags: [C] run in these tests, [I] inferred. Emulator only.
//!
//! HP: stage 2's RSA check parks the boot, so earlier work found nothing past it. A reviewed setting
//! put the skip in the profile's `quirks` (a guarded patch of emulated RAM, never of an image); with it the HP
//! application boots, the `main_loop` is reached, and earlier work added the application's register rows.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;

/// Once per pass of the loop whose head is 0x20f774 in both Samsung builds [C: equal hit counts, 693 each, in a run].
const SAMSUNG_MAIN_LOOP: u32 = 0x21_01a3;

/// Once per pass on HP U28 [C: zero misses, 1660 ticks and ~3,953,380 instructions every pass over 40 consecutive
/// passes, first reached at instruction 94,467,386]. Reached only with the `stage2-verify-skip` quirk.
const HP_MAIN_LOOP: u32 = 0x29_4be3;
/// The stage-2 verifier's entry, and the loop stage 2 parks in when the check does not pass.
const HP_VERIFY: u32 = 0x0100_e638;
const HP_PARK: u32 = 0x0100_0316;

fn image(fragment: &str) -> Option<Vec<u8>> {
    let mut stack = vec![repo_file("firmware-library/mstar/mst9u4")?];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).ok()?.flatten() {
            let path = e.path();
            let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("").to_owned();
            if path.is_dir() {
                stack.push(path);
            } else if name.contains(fragment)
                && name.contains("update-image")
                && path.extension().is_some_and(|x| x == "bin")
            {
                return emu_core::dump::read(path).ok();
            }
        }
    }
    eprintln!("skip: no image {fragment}");
    None
}

fn sidecar(name: &str) -> serde_json::Map<String, serde_json::Value> {
    let path = repo_file(&format!("emulator-rs/data/boards/registers/{name}.registers.json")).unwrap();
    serde_json::from_str::<serde_json::Value>(&std::fs::read_to_string(path).unwrap())
        .unwrap()
        .as_object()
        .unwrap()
        .clone()
}

/// The rows of a sidecar that came from a discovery run on that board.
fn found_rows(name: &str) -> Vec<(String, serde_json::Value)> {
    sidecar(name).into_iter().filter(|(_, r)| r["note"].as_str().is_some_and(|n| n.starts_with("from "))).collect()
}

#[test]
fn promoted_rows_are_graded_noted_and_in_the_table() {
    // (profile, sidecar, rows, [C, I, U]): the overlays (re-run: same rows and grades) minus rows already held.
    for (board, side, n, grades) in [
        ("lg-28mq780", "lg-28mq780", 21, [2, 11, 8]),
        ("dough-spectrum-one", "dough-spectrum-one", 21, [2, 8, 11]),
        ("hp-u28", "hp-u28", 10, [1, 3, 6]),
    ] {
        let rows = found_rows(side);
        assert_eq!(rows.len(), n, "{board}");
        let table = embedded(board).unwrap().load_table().unwrap();
        let mut seen = [0, 0, 0];
        for (addr, r) in &rows {
            assert!(table.get(u32::from_str_radix(&addr[2..], 16).unwrap()).is_some(), "{board} {addr}");
            let note = r["note"].as_str().unwrap();
            match r["grade"].as_str() {
                Some("C") => seen[0] += 1,
                Some("I") => seen[1] += 1,
                Some("U") => {
                    seen[2] += 1;
                    assert!(note.contains("never upgraded"), "{board} {addr}: a U row keeps its mark");
                }
                g => panic!("{board} {addr}: grade {g:?}"),
            }
        }
        assert_eq!(seen, grades, "{board}: grades kept, none upgraded");
    }
    // Samsung extends the LG table and so holds the same rows; it has no sidecar rows of its own to add.
    assert!(found_rows("samsung-odyssey-g5").is_empty());
    let t = embedded("samsung-odyssey-g5").unwrap().load_table().unwrap();
    for (addr, _) in found_rows("lg-28mq780") {
        assert!(t.get(u32::from_str_radix(&addr[2..], 16).unwrap()).is_some(), "samsung {addr}");
    }
}

#[test]
fn hp_application_rows_are_graded_inferred_and_in_the_table() {
    // 15 new addresses plus the write-only 0xa0201f58 widened by a read; all borrowed, none confirmed by value.
    let rows: Vec<_> = sidecar("hp-u28")
        .into_iter()
        .filter(|(_, r)| r["note"].as_str().is_some_and(|n| n.starts_with("discover row")))
        .collect();
    assert_eq!(rows.len(), 16);
    let table = embedded("hp-u28").unwrap().load_table().unwrap();
    for (addr, r) in &rows {
        assert!(table.get(u32::from_str_radix(&addr[2..], 16).unwrap()).is_some(), "{addr}");
        assert_eq!((r["grade"].as_str(), r["assumed_zero"].as_bool()), (Some("I"), Some(true)), "{addr}");
    }
}

#[test]
fn only_hp_patches_and_the_patch_is_the_guarded_verifier_skip() {
    let hp = embedded("hp-u28").unwrap();
    let patches: Vec<_> = hp.quirks.iter().filter_map(|q| q.patch.as_ref().map(|p| (q.id.as_str(), p))).collect();
    let [(id, p)] = patches[..] else { panic!("one patch: {patches:?}") };
    assert_eq!((id, p.at), ("stage2-verify-skip", HP_VERIFY));
    assert_eq!(
        (p.expect.as_slice(), p.replace.as_slice()),
        (&[0xfc, 0x21, 0xfd, 0x10][..], &[0x98, 0x60, 0x85, 0x29][..])
    );
    assert!(hp.clone().without_quirks().quirks.is_empty());
    let lg = embedded("lg-27gp950").unwrap();
    let lg: Vec<_> = lg.quirks.iter().filter_map(|q| q.patch.as_ref().map(|p| (q.id.as_str(), p.at))).collect();
    assert_eq!(lg, [("window-rate-branch-skip", 0x2a_9d0c)]);
    for other in embedded_ids().into_iter().filter(|i| !["hp-u28", "lg-27gp950"].contains(i)) {
        assert!(embedded(other).unwrap().quirks.iter().all(|q| q.patch.is_none()), "{other}");
    }
}

#[test]
fn quirks_are_validated_and_not_inherited() {
    let child = |quirks: &str| Board::parse(&format!(r#"{{"extends":"hp-u28","id":"hp-child"{quirks}}}"#));
    assert!(child("").unwrap().quirks.is_empty(), "a child does not inherit the base's patch");
    let one = |entry: &str| child(&format!(r#","quirks":{{"status":"proposed","entries":[{entry}]}}"#));
    let patch = |at: &str, new: &str| {
        one(&format!(r#"{{"id":"a","kind":"ram_patch","evidence":"t","at":"{at}","expect":"0011","replace":"{new}"}}"#))
    };
    assert_eq!(patch("0x1000", "2233").unwrap().quirks.len(), 1);
    assert!(patch("0x1000", "22").is_err(), "lengths differ");
    assert!(patch("0xa0000000", "2233").is_err(), "not RAM");
    assert!(one(r#"{"id":"a","kind":"note","evidence":"t","at":"0x1000"}"#).is_err(), "a note patches nothing");
    assert!(one(r#"{"id":"a","kind":"flash_patch","evidence":"t"}"#).is_err(), "there is no image patch kind");
}

#[test]
fn write_only_rows_are_the_confirmed_ones() {
    for side in ["lg-28mq780", "dough-spectrum-one", "hp-u28"] {
        for (addr, r) in found_rows(side) {
            let c = r["grade"] == "C";
            assert_eq!(c, r["access"] == "w", "{side} {addr}: C rows are the write-only ones");
            assert_eq!(r["assumed_zero"], !c, "{side} {addr}");
        }
    }
}

#[test]
fn samsung_main_loop_is_shared_by_both_builds_and_nothing_else_moved() {
    let b = embedded("samsung-odyssey-g5").unwrap();
    assert_eq!(b.hooks.main_loop, Some(SAMSUNG_MAIN_LOOP));
    for id in ["1005.3", "1012.1"] {
        let build = b.builds.iter().find(|x| x.id == id).unwrap();
        let h = b.with_build(build).unwrap().hooks;
        assert_eq!(h.main_loop, Some(SAMSUNG_MAIN_LOOP), "{id}");
        // Earlier work added the power-down routine of both builds.
        assert_eq!(h.standby, Some(0x21_387e), "{id}");
        assert_eq!((h.pm_read, h.pm_key_xdata, h.flash_read, h.module_load), (None, None, None, None));
    }
    assert_eq!(embedded("lg-28mq780").unwrap().hooks.main_loop, Some(0x25_eb8e), "LG keeps its confirmed loop");
}

#[test]
fn hp_main_loop_is_confirmed() {
    let b = embedded("hp-u28").unwrap();
    assert_eq!(b.hooks.main_loop, Some(HP_MAIN_LOOP));
    assert_eq!((b.hooks.standby, b.hooks.pm_read, b.hooks.pm_key_xdata), (None, None, None), "only main_loop moved");
}

#[test]
fn unconfirmed_candidates_stay_out() {
    {
        let (id, b) = ("dough-spectrum-one", embedded("dough-spectrum-one").unwrap());
        assert_eq!(
            (b.hooks.main_loop, b.hooks.standby, b.hooks.pm_read, b.hooks.pm_key_xdata),
            (None, None, None, None),
            "{id}: nothing at the top level"
        );
        for build in &b.builds {
            let h = b.with_build(build).unwrap().hooks;
            assert!(h.main_loop.is_some(), "{id} {}: one is known for each build", build.id);
            assert_eq!((h.standby, h.pm_read, h.pm_key_xdata), (None, None, None), "{id} {}", build.id);
        }
    }
    // No key events exist for these boards (the key path was not identified; earlier work later found the Samsung one, see
    // `board_keys_samsung.rs`, the LG code frame, see `board_keys_lg.rs`), and no Samsung, LG or HP PM peer.
    assert!(embedded("hp-u28").unwrap().events.events.keys().all(|k| !k.starts_with("key_press")));
    for id in ["samsung-odyssey-g5", "lg-28mq780", "hp-u28"] {
        assert!(embedded(id).unwrap().pm_peer().is_none(), "{id}");
    }
    assert!(embedded("dough-spectrum-one").unwrap().pm_peer().is_some(), "Dough keeps its peer");
}

fn boots_clean(fragment: &str, board: &str, insns: u64) {
    let Some(img) = image(fragment) else { return };
    let m = cache::booted(&img, board, &BootTarget::Steps(insns)).unwrap();
    assert!(m.cpu.icount >= insns, "{fragment}: ran to {} without an unknown register", m.cpu.icount);
}

#[test]
#[ignore = "boots of 400M instructions on library images"]
fn images_run_with_no_unknown_register() {
    boots_clean("lg-28mq780_3.03", "lg-28mq780", 400_000_000);
    boots_clean("es07dc9-101", "dough-spectrum-one", 400_000_000);
    boots_clean("es07d02-101", "dough-spectrum-one", 400_000_000);
    boots_clean("samsung-odyssey-g5-lc34g55t_1005.3", "samsung-odyssey-g5", 450_000_000);
    boots_clean("samsung-odyssey-g5-lc34g55t_1012.1", "samsung-odyssey-g5", 450_000_000);
    boots_clean("hp-u28-4k-hdr_1.0.4.0", "hp-u28", 100_000_000);
}

#[test]
#[ignore = "two boots of about 100M instructions on the HP library image"]
fn hp_reaches_the_main_loop_only_with_the_quirk() {
    let Some(img) = image("hp-u28-4k-hdr_1.0.4.0") else { return };
    let mut m = Machine::from_board(&img, embedded("hp-u28").unwrap()).unwrap();
    m.run_until(&[HP_MAIN_LOOP], 200_000_000).unwrap();
    assert_eq!(m.cpu.icount, 94_467_386);
    assert_eq!(m.read_memory(HP_VERIFY, 4).unwrap(), [0x98, 0x60, 0x85, 0x29]);
    let log = m.quirk_log();
    assert_eq!(log.len(), 1, "{log:?}");
    assert!(log[0].contains("stage2-verify-skip") && log[0].contains("applied at instruction 11122"), "{log:?}");
    for _ in 0..40 {
        m.run_until(&[HP_MAIN_LOOP], 10_000_000).unwrap();
        assert_eq!(m.cpu.pc, HP_MAIN_LOOP);
    }

    let mut stock = Machine::from_board(&img, embedded("hp-u28").unwrap().without_quirks()).unwrap();
    stock.step(200_000_000).unwrap();
    assert_eq!(stock.cpu.pc, HP_PARK, "without the quirk stage 2 parks");
    assert!(stock.quirk_log().is_empty());
}

#[test]
#[ignore = "boot of 121M to 135M instructions on library images"]
fn samsung_builds_reach_the_main_loop_and_run_passes() {
    for (fragment, first) in
        [("samsung-odyssey-g5-lc34g55t_1005.3", 120_993_053u64), ("samsung-odyssey-g5-lc34g55t_1012.1", 135_211_194)]
    {
        let Some(img) = image(fragment) else { continue };
        let mut m = cache::booted(&img, "samsung-odyssey-g5", &BootTarget::MAIN_LOOP).unwrap();
        assert_eq!((m.cpu.pc, m.cpu.icount), (SAMSUNG_MAIN_LOOP, first), "{fragment}: first arrival");
        let mut s = Session::attach(&mut m, true).unwrap();
        assert_eq!(s.run(&mut m, 3_000).unwrap(), RunEnd::Time);
        assert!(s.elapsed(&mut m).unwrap() >= 3_000);
        assert!((60..=130).contains(&s.passes), "{fragment}: passes in 3000 ticks: {}", s.passes);
        assert_eq!(m.cpu.pc, SAMSUNG_MAIN_LOOP, "every pass ends at the profile's main loop");
        s.close(&mut m);
    }
}
