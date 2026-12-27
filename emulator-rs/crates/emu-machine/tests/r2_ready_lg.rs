//! The ready signal of the stubbed Secure R2 on the LG 28MQ780: that board only, with no
//! doorbell rule, so nothing is answered. The boot test needs the firmware library's image.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::print_stderr)]

use emu_bus::Kind;
use emu_machine::{Board, Machine, embedded};

/// The application's ready check: `DONE` (or its other word) at 0x103300, then `OK` at 0x10337a; returns 1 if both hold.
const READY_CHECK: u32 = 0x21_4e76;
const STATUS: [u32; 6] = [0xA020_6600, 0xA020_6601, 0xA020_6604, 0xA020_6605, 0xA020_66F4, 0xA020_66F5];
const DOORBELL: u32 = 0xA020_0A88;
const IMAGE: &str = "firmware-library/mstar/mst9u4/lg-28mq780/lg-28mq780_3.03_update-image_966b3b38e7a1.bin";

fn has(board: &Board, kind: &str) -> bool {
    board.devices.iter().any(|d| d.kind == kind)
}

#[test]
fn only_the_lg_28mq780_has_it_and_the_boards_that_extend_it_do_not() {
    let lg = embedded("lg-28mq780").unwrap();
    assert!(has(&lg, "r2-ready") && !has(&lg, "r2-stub"));
    assert_eq!(lg.devices.len(), embedded("dell-up2718q").unwrap().devices.len() + 1, "appended to the inherited list");
    let table = lg.load_table().unwrap();
    assert!(STATUS.iter().all(|&a| table.allows(a, Kind::Read, 0)));
    assert!(!table.allows(DOORBELL, Kind::Write, 0), "no doorbell row: a request stops a strict run");
    for id in ["lg-27gp950", "samsung-odyssey-g5", "dell-up2718q"] {
        let other = embedded(id).unwrap();
        assert!(!has(&other, "r2-ready") && !has(&other, "r2-stub"), "{id}");
        let table = other.load_table().unwrap();
        assert!(STATUS.iter().all(|&a| !table.allows(a, Kind::Read, 0)), "{id}");
    }
}

#[test]
fn the_applications_own_ready_check_passes_after_the_boot() {
    let Some(path) = emu_testkit::repo_file(IMAGE) else {
        eprintln!("skipped: no LG 28MQ780 image");
        return;
    };
    let image = emu_core::dump::read(path).unwrap();
    let mut m = Machine::from_board(&image, embedded("lg-28mq780").unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    m.run_until(&[main_loop], 600_000_000).unwrap();
    assert_eq!(m.cpu.pc, main_loop);
    assert!(m.r2_ready());
    m.call(READY_CHECK, &[], &[], 1_000_000).unwrap();
    assert_eq!((m.cpu.pc, m.cpu.r[3]), (Machine::CALL_RETURN, 1));
    assert!(m.r2_requests().is_empty(), "there is no doorbell rule");
}
