//! The two Dell UP3218K profiles (M2T204 `dell-up3218k`, M2T102 `dell-up3218k-m2t102`) promoted.
//!
//! Default tier: the profiles load, carry the per-image handler, tick word and hooks, share one register sidecar whose
//! rows each have a grade and a note, and are told apart by the descriptor words. Ignored tier (needs the local
//! firmware library, git-ignored; skips with a message when an image is absent): both images boot to the main loop,
//! leave the delay spin, reach the standby routine with no signal within the pinned windows, and run 300M instructions
//! with no unknown register; with the `DisplayPort` 4K60 signal model both run 30000 ticks strict. Emulator only.
//! Tags: [I] inferred, [C] the runs below.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::*;
use emu_testkit::repo_file;

struct Image {
    board: &'static str,
    file: &'static str,
    handler: u32,
    tick_word: u32,
    delay_ms: u32,
    main_loop: u32,
    /// Descriptor words at 0x10008 that tell the two images apart.
    descriptor: [u8; 8],
}

const IMAGES: [Image; 2] = [
    Image {
        board: "dell-up3218k",
        file: "dell-up3218k_M2T204_update-image_dc25f35062a5.bin",
        handler: 0x2a_21b2,
        tick_word: 0x37_5634,
        delay_ms: 0x29_8a5e,
        main_loop: 0x25_a9b2,
        descriptor: [0x61, 0x8a, 0x28, 0x00, 0xe1, 0x8a, 0x0b, 0x00],
    },
    Image {
        board: "dell-up3218k-m2t102",
        file: "dell-up3218k_M2T102_update-image_5b6a81d04eb8.bin",
        handler: 0x2a_15c2,
        tick_word: 0x37_4f6c,
        delay_ms: 0x29_7e6f,
        main_loop: 0x25_a94b,
        descriptor: [0x7b, 0x82, 0x28, 0x00, 0xfb, 0x82, 0x0b, 0x00],
    },
];
const STANDBY: u32 = 0x20_ff57;

fn image(i: &Image) -> Option<Vec<u8>> {
    let Some(path) = repo_file(&format!("firmware-library/extracted/up3218k/{}", i.file)) else {
        eprintln!("skip: no image {}", i.file);
        return None;
    };
    emu_core::dump::read(path).ok()
}

#[test]
fn profiles_load_with_their_own_interrupt_and_hooks() {
    for i in &IMAGES {
        let b = embedded(i.board).unwrap();
        let int = b.interrupt;
        assert_eq!((int.handler, int.tick_word), (Some(i.handler), Some(i.tick_word)), "{}", i.board);
        assert_eq!(
            (b.hooks.delay_ms, b.hooks.main_loop, b.hooks.standby),
            (Some(i.delay_ms), Some(i.main_loop), Some(STANDBY))
        );
        // Earlier work added the PM read hook [I]; module_load and flash_read are still not found.
        assert_eq!(
            (b.hooks.pm_read, b.hooks.pm_key_xdata, b.hooks.module_load, b.hooks.flash_read),
            (Some(0x20_fecb), Some(0x5f80), None, None)
        );
        assert!(
            b.events.status.is_some()
                && b.family == "dell-up3218k"
                && b.fixed_reads.len() == 12
                && b.devices.len() == 3
        );
    }
}

/// `emu boot` needs these four; without them it stops with "no entry for stage2".
#[test]
fn both_images_have_the_boot_milestones() {
    for i in &IMAGES {
        let b = embedded(i.board).unwrap().boot;
        assert_eq!(
            (b.stage2, b.prefix, b.app_entry, b.app_entry_from_prefix),
            (Some(0x0100_0100), Some(0x0020_0100), None, Some(0x0020_01c4)),
            "{}",
            i.board
        );
    }
}

#[test]
fn the_two_images_are_told_apart_by_the_descriptor_words() {
    for (n, i) in IMAGES.iter().enumerate() {
        let b = embedded(i.board).unwrap();
        // A synthetic image carrying only this board's identity checks matches this board and not the other.
        let mut img = vec![0u8; 2_334_756];
        for c in &b.identify.checks {
            img[c.at as usize..c.at as usize + c.bytes.len()].copy_from_slice(&c.bytes);
        }
        assert_eq!(&img[0x10008..0x10010], &i.descriptor);
        match Board::detect_embedded(&img).unwrap() {
            Decision::Matched(m) => assert_eq!(m.board, i.board),
            other => panic!("{other:?}"),
        }
        assert!(embedded(IMAGES[1 - n].board).unwrap().check_image(&img).is_err());
    }
}

#[test]
fn the_shared_sidecar_parses_and_every_row_is_graded() {
    let path = repo_file("emulator-rs/data/boards/registers/dell-up3218k.registers.json").unwrap();
    let rows: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let rows = rows.as_object().unwrap();
    assert_eq!(
        rows.len(),
        340,
        "263 discover overlay rows, 73 bootstrap rows, 3 added rows and 1 STOPS row (two more were widened in place)"
    );
    let (mut u, mut c, mut inferred) = (0, 0, 0);
    for (addr, r) in rows {
        assert!(r["note"].as_str().is_some_and(|n| !n.is_empty()), "{addr}: note");
        match r["grade"].as_str() {
            Some("U") => u += 1,
            Some("C") => c += 1,
            Some("I") => inferred += 1,
            g => panic!("{addr}: grade {g:?}"),
        }
    }
    assert_eq!(
        (u, c, inferred),
        (121, 104, 115),
        "added grades kept (41 overlay I + 73 bootstrap I), 3 added rows graded U, 1 STOPS row graded I"
    );
    for i in &IMAGES {
        let t = embedded(i.board).unwrap().load_table().unwrap();
        assert!(t.addresses().count() > 3000, "{}: the Dell base plus the sidecar", i.board);
        assert!(rows.keys().all(|a| t.get(u32::from_str_radix(&a[2..], 16).unwrap()).is_some()), "{}", i.board);
    }
}

#[test]
fn sidecar_on_disk_equals_the_embedded_table() {
    for i in &IMAGES {
        let b = embedded(i.board).unwrap();
        let path = repo_file("emulator-rs/data/boards/registers/dell-up3218k.registers.json").unwrap();
        let disk = Board::load_file(&repo_file(&format!("emulator-rs/data/boards/{}.json", i.board)).unwrap()).unwrap();
        assert_eq!(disk.registers.extra, b.registers.extra);
        assert_eq!(disk.load_table().unwrap().addresses().count(), b.load_table().unwrap().addresses().count());
        assert!(path.exists());
    }
}

/// Boots to the main loop, runs a pinned 30000-tick session window (the tick word advances, passes are made), then on a
/// fresh machine runs to the standby routine (no signal) and on to its closing spin.
fn runs(i: &Image, main_loop_at: (u64, u64), passes: u64) {
    let Some(img) = image(i) else { return };
    let mut m = Machine::from_board(&img, embedded(i.board).unwrap()).unwrap();
    m.run_until(&[i.main_loop], 300_000_000).unwrap();
    assert!((main_loop_at.0..=main_loop_at.1).contains(&m.cpu.icount), "{}: main loop at {}", i.board, m.cpu.icount);
    let mut s = Session::attach(&mut m, true).unwrap();
    assert_eq!(s.run(&mut m, 30_000).unwrap(), RunEnd::Time, "{}", i.board);
    s.close(&mut m);
    assert_eq!(
        s.passes, passes,
        "{}: main-loop passes in 30000 ticks (1228 and 1230; 1447 and 1444 with the delay_busy hook)",
        i.board
    );
    let mut m = Machine::from_board(&img, embedded(i.board).unwrap()).unwrap();
    m.run_until(&[STANDBY], 200_000_000).unwrap();
    assert!((135_000_000..=150_000_000).contains(&m.cpu.icount), "{}: standby at {}", i.board, m.cpu.icount);
    m.step(5_000_000).unwrap();
    assert_eq!(m.cpu.pc, 0x20_ffa1, "{}: the standby routine ends in its spin with interrupts disabled", i.board);
}

#[test]
#[ignore = "boot of 110M instructions, needs the local firmware library"]
fn m2t204_reaches_main_loop_and_standby() {
    runs(&IMAGES[0], (107_000_000, 109_000_000), 1447);
}

#[test]
#[ignore = "boot of 110M instructions, needs the local firmware library"]
fn m2t102_reaches_main_loop_and_standby() {
    runs(&IMAGES[1], (107_500_000, 109_500_000), 1444);
}

#[test]
#[ignore = "300M instructions per image, needs the local firmware library"]
fn both_images_run_300m_with_no_unknown_register() {
    for i in &IMAGES {
        let Some(img) = image(i) else { continue };
        let mut m = Machine::from_board(&img, embedded(i.board).unwrap()).unwrap();
        m.step(300_000_000).unwrap_or_else(|e| panic!("{}: {e}", i.board));
        assert!(m.cpu.icount >= 300_000_000, "{}", i.board);
    }
}

/// [C]: with the 4K60 source attached the strict run no longer stops at 0xa0263224 (three learn rows added) and
/// the LUT upload port start byte at 0xa02057f9 no longer wedges the poll at pc 0x2424a3 (device `upg6-lut-port-start`,
/// the KTC and GP27U model). Pass counts as measured with `emu run --ticks 30000 --signal dp4k60` (1353 became 1355 and 1359 became 1360 once the
/// `hooks.pm_xdata` row 0x5f97 = 0x10 makes the main loop run the orientation handler; 1367 and 1374, busy delays skipped).
#[test]
#[ignore = "boot of 200M instructions per image, needs the local firmware library"]
fn both_images_run_30000_ticks_with_a_signal_strict() {
    for (i, passes) in IMAGES.iter().zip([1367, 1374]) {
        let Some(img) = image(i) else { continue };
        let mut m = Machine::from_board(&img, embedded(i.board).unwrap()).unwrap();
        m.run_until(&[i.main_loop], 300_000_000).unwrap();
        let mut s = Session::attach(&mut m, true).unwrap();
        m.attach_signal(&emu_devices::inputsignal::displayport_4k60());
        assert_eq!(s.run(&mut m, 30_000).unwrap(), RunEnd::Time, "{}", i.board);
        s.close(&mut m);
        assert_eq!(s.passes, passes, "{}: main-loop passes in 30000 ticks with the signal", i.board);
    }
}
