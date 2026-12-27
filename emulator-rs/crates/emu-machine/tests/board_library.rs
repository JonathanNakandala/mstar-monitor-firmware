//! Board profiles for every firmware the library holds: each update image is detected as its own board (and
//! build), boots strictly to the application startup at pinned instruction counts, and the board's interrupt dispatcher
//! delivers ticks. Tests skip when the library files are absent (the binaries are git-ignored).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;
use std::path::PathBuf;

mod board_library_cases;
use board_library_cases::CASES;

fn library_files() -> Vec<PathBuf> {
    let Some(root) = repo_file("firmware-library") else { return Vec::new() };
    let mut files = Vec::new();
    let mut stack = vec![root];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).unwrap().flatten() {
            let path = e.path();
            if path.is_dir() {
                stack.push(path);
            } else if matches!(path.extension().and_then(|x| x.to_str()), Some("bin" | "dat")) {
                files.push(path);
            }
        }
    }
    files.sort();
    files
}

fn find(fragment: &str) -> Option<Vec<u8>> {
    let path = library_files().into_iter().find(|p| {
        let n = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
        n.contains(fragment) && (n.contains("update-image") || n.contains("full-dump"))
    })?;
    emu_core::dump::read(path).ok()
}

fn decision(image: &[u8]) -> (String, Option<String>) {
    match Board::detect_embedded(image).unwrap() {
        Decision::Matched(m) => {
            let board = embedded(&m.board).unwrap();
            let build = board.build_of(image).unwrap().map(|b| b.id.clone());
            (m.board, build)
        }
        other => (format!("{other:?}"), None),
    }
}

#[test]
fn every_held_update_image_is_detected_as_its_board_and_build() {
    let mut seen = 0;
    for (fragment, board, build, _, _) in CASES {
        let Some(image) = find(fragment) else { continue };
        let (got, got_build) = decision(&image);
        assert_eq!(&got, board, "{fragment}");
        assert_eq!(got_build.unwrap_or_default(), *build, "{fragment}: build");
        seen += 1;
    }
    eprintln!("{seen} of {} held images checked", CASES.len());
}

/// The images whose board has an interrupt dispatcher: after the application is reached they must deliver ticks and skip delays.
const TICK_FRAGMENTS: &[&str] = &[
    "ktc-m27p20p_M2720-2.0.3A",
    "cooler-master-gp27u_1.45",
    "lg-28mq780_3.03",
    "samsung-odyssey-g5-lc34g55t_1012.1",
    "dough-spectrum-one_es07d03-108",
];

/// One image of CASES, booted ONCE (was one test booting every image in turn, then a second test booting five of them
/// again): strictly to the application startup with the pinned counts, and, for the boards with a dispatcher, 40 million
/// more instructions that must deliver ticks and skip delays (the same machine state the separate test reached).
fn boots_strictly_to_its_application_startup(case: usize) {
    let (fragment, board, _, counts, pc) = &CASES[case];
    let Some(image) = find(fragment) else { return };
    // One cached boot to the application entry; the icounts of the stage 2 and prefix entries are in the machine's
    // milestones and the application entry is where it stopped (`snapshot_cache.rs` shows that this is the same
    // machine as stopping at each phase in turn).
    let mut m = cache::booted(&image, board, &BootTarget::Phase(Phase::App)).unwrap();
    assert!(!m.is_learning());
    let at = |name: &str| m.milestones().iter().find(|(n, _)| n == name).map(|(_, i)| *i).unwrap();
    let got = [at("stage2"), at("prefix"), m.cpu.icount];
    assert_eq!((got, m.cpu.pc), (*counts, *pc), "{fragment} on {board}");
    assert_eq!(m.board().id, *board);
    if TICK_FRAGMENTS.contains(fragment) {
        let before = m.now().unwrap();
        m.step(40_000_000).unwrap();
        assert!(m.interrupts() > 10_000, "{board}: ticks delivered");
        assert!(m.now().unwrap() > before, "{board}: the tick word counts");
        assert!(m.skipped_delays() > 0, "{board}: delay routines found and skipped");
    }
}

/// One #[test] per CASES row, in table order, so nextest runs the boots on separate cores.
macro_rules! one_test_per_image {
    ($($name:ident = $index:expr;)*) => {
        $(#[test] fn $name() { boots_strictly_to_its_application_startup($index); })*
        const TESTED: &[usize] = &[$($index),*];
    };
}

one_test_per_image! {
    boots_gp27u_1_45 = 0;
    boots_dell_update_image = 1;
    boots_dough_es07d02_101 = 2;
    boots_dough_es07d02_beta01_rev1167 = 3;
    boots_dough_es07d03_102 = 4;
    boots_dough_es07d03_104 = 5;
    boots_dough_es07d03_105 = 6;
    boots_dough_es07d03_106 = 7;
    boots_dough_es07d03_107 = 8;
    boots_dough_es07d03_108 = 9;
    boots_dough_es07d03_beta_03 = 10;
    boots_dough_es07d03_beta01_rev1149 = 11;
    boots_dough_es07d03_beta02_rev1169 = 12;
    boots_dough_es07dc9_100 = 13;
    boots_dough_es07dc9_101 = 14;
    boots_ktc_m27p20p = 15;
    boots_lg_28mq780 = 16;
    boots_samsung_g5_1005_3 = 17;
    boots_samsung_g5_1012_1 = 18;
}

#[test]
fn every_row_of_the_table_has_its_own_boot_test_and_every_tick_image_is_in_the_table() {
    assert_eq!(TESTED, (0..CASES.len()).collect::<Vec<_>>().as_slice(), "one test per CASES row, in order");
    for fragment in TICK_FRAGMENTS {
        assert!(CASES.iter().any(|c| c.0 == *fragment), "{fragment}");
    }
}

#[test]
fn the_application_milestone_follows_each_build() {
    // Thirteen Dough builds, one profile: the application startup address differs per image and is read from the prefix.
    let pcs: std::collections::BTreeSet<u32> =
        CASES.iter().filter(|c| c.1 == "dough-spectrum-one").map(|c| c.4).collect();
    assert_eq!(pcs.len(), CASES.iter().filter(|c| c.1 == "dough-spectrum-one").count(), "distinct per build");
    let Some(image) = find("dough-spectrum-one_es07d03-107") else { return };
    let board = embedded("dough-spectrum-one").unwrap();
    assert_eq!(board.boot.app_entry, None, "the profile itself has no fixed address");
    let for_image = board.for_image(&image).unwrap();
    assert_eq!(for_image.boot.app_entry, Some(0x26_e4fd));
    assert_eq!(for_image.build_id.as_deref(), Some("es07d03-107"));
    assert_eq!(for_image.interrupt.handler, Some(0x2a_69ed));
    assert_eq!(for_image.interrupt.tick_word, Some(0x47_8c14));
}

#[test]
fn ktc_and_gp27u_run_past_their_former_application_halt_without_a_register_fault() {
    // Before these two parked in a deliberate self-loop (KTC 0x23da84 at 141,818,114; GP27U 0x23d16b at
    // 123,663,220) because nothing answered the application's mailbox hello (not a Secure R2 exchange); the boards' mailbox-hello boot-stub answers it.
    for (fragment, board, halt) in [
        ("ktc-m27p20p_M2720-2.0.3A", "ktc-m27p20p", 0x23_da84),
        ("cooler-master-gp27u_1.45", "cooler-master-gp27u", 0x23_d16b),
    ] {
        let Some(image) = find(fragment) else { continue };
        let m = cache::booted(&image, board, &BootTarget::Steps(200_000_000)).unwrap();
        assert_ne!(m.cpu.pc, halt, "{board}");
    }
}

#[test]
fn the_hp_image_parks_in_stage_two_without_the_quirk() {
    let Some(image) = find("hp-u28-4k-hdr_1.0.4.0") else { return };
    assert_eq!(decision(&image).0, "hp-u28");
    let mut m = Machine::from_board(&image, embedded("hp-u28").unwrap().without_quirks()).unwrap();
    m.run_to_phase(Phase::Stage2).unwrap();
    assert_eq!(m.cpu.icount, 9119);
    assert_eq!(m.run_until(&[0x0100_0316], 100_000_000).unwrap(), 0x0100_0316, "the one-instruction loop of stage 2");
    assert_eq!(m.phase(), Phase::Stage2, "the application is never reached");
}

#[test]
fn no_other_library_file_is_claimed_by_a_profile() {
    let mut claimed = 0;
    for path in library_files() {
        let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("").to_owned();
        let image = emu_core::dump::read(&path).unwrap();
        // Update images under their vendor's own name.
        let vendor_named =
            (name.starts_with("Dell-S718QL-") && name.ends_with("MERGE.bin")) || name.starts_with("27GP950_MSTAR_");
        // Straight in `firmware-library/`: a file with a name of its owner's choice, which does not say what is in it.
        let own_name = path.parent().is_some_and(|d| d.ends_with("firmware-library"));
        let held = name.contains("update-image") || name.contains("full-dump") || vendor_named || own_name;
        match Board::detect_embedded(&image).unwrap() {
            Decision::Matched(m) => {
                assert!(held, "{name} is not a flash image but matched {}", m.board);
                claimed += 1;
            }
            Decision::Ambiguous(ids) => panic!("{name}: ambiguous {ids:?}"),
            Decision::Unknown(_) => {}
        }
    }
    eprintln!("{claimed} library files matched a profile");
}
