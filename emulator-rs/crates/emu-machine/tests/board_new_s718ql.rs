//! The Dell S718QL projector profile (MST9U3, application load address 0x180000).
//!
//! Default tier: the profile loads, its table loads, it withholds 0107 and the PM span, and an image is told apart by
//! its own checks. Ignored tier (needs the git-ignored `firmware-library/Dell-S718QL-MERGE.bin`, skips when absent):
//! the image is detected as this board and the strict run reaches the main loop. The one write of the Secure R2 release
//! register 0xa0201d00 is accepted and logged; nothing runs behind it.
//! Emulator only: nothing here says anything about a real projector.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use emu_machine::*;
use emu_testkit::repo_file;

const ID: &str = "dell-s718ql";
/// Head of the endless loop of the application's main function, in M0R005.
const MAIN_LOOP: u32 = 0x1f_3a7f;
/// The same place in M0R006.
const MAIN_LOOP_M0R006: u32 = 0x1f_3de9;

#[test]
fn profile_loads_and_withholds_the_protected_spans() {
    let b = embedded(ID).unwrap();
    assert_eq!(b.soc, "MST9U3");
    assert_eq!(b.boot.prefix, Some(0x18_0100));
    assert_eq!(b.hooks.main_loop, Some(MAIN_LOOP));
    assert_eq!(b.dma.withheld, [(0x1_0100, 0x1_96c0)]);
    assert_eq!(b.dma.withheld_partitions, [0x0107]);
    assert!(b.load_table().is_ok());
    assert!(b.check_image(&vec![0xff; 0x0100_0000]).is_err());
}

#[test]
#[ignore = "needs the firmware library; about half a billion instructions"]
fn image_is_detected_and_reaches_the_main_loop_with_the_release_write_logged() {
    let Some(flash) = repo_file("firmware-library/Dell-S718QL-MERGE.bin").and_then(|p| emu_core::dump::read(p).ok())
    else {
        eprintln!("skip: no S718QL image");
        return;
    };
    match Board::detect_embedded(&flash).unwrap() {
        Decision::Matched(m) => assert_eq!(m.board, ID),
        other => panic!("{other:?}"),
    }
    let mut m = Machine::from_board(&flash, embedded(ID).unwrap()).unwrap();
    let got = m.run_until(&[MAIN_LOOP], 600_000_000);
    eprintln!("result {got:x?} at instruction {}, writes {:?}", m.cpu.icount, m.release_writes());
    got.unwrap();
    m.run_ticks(25_000, 600_000_000).unwrap();
    let writes = m.release_writes();
    assert_eq!(writes.len(), 1, "{writes:?}");
    assert_eq!((writes[0].value, writes[0].size, writes[0].pc), (0x2f, 2, Some(0x20_e8da)));
}

#[test]
fn m0r006_gets_its_own_addresses_and_any_other_image_keeps_those_of_m0r005() {
    let mut image = vec![0xff; 0x1_1000];
    image[0x1_0014..0x1_0018].copy_from_slice(&[0x96, 0x9e, 0xd8, 0x85]);
    let new = embedded(ID).unwrap().for_image(&image).unwrap();
    assert_eq!(new.build_id.as_deref(), Some("m0r006"));
    assert_eq!((new.hooks.main_loop, new.boot.app_entry), (Some(MAIN_LOOP_M0R006), Some(0x20_ed77)));
    assert_eq!((new.boot.prefix, new.dma.withheld_partitions.as_slice()), (Some(0x18_0100), &[0x0107][..]));
    image[0x1_0014] = 0;
    let old = embedded(ID).unwrap().for_image(&image).unwrap();
    assert_eq!((old.build_id, old.hooks.main_loop, old.boot.app_entry), (None, Some(MAIN_LOOP), Some(0x20_e903)));
}

#[test]
#[ignore = "needs the firmware library; about half a billion instructions"]
fn m0r006_reaches_its_main_loop_and_its_clock_runs() {
    let name = "dell-s718ql_M0R006_update-image_f5d3d1094704.bin";
    let path = format!("firmware-library/mstar/mst9u3/dell-s718ql/{name}");
    let Some(flash) = repo_file(&path).and_then(|p| emu_core::dump::read(p).ok()) else {
        eprintln!("skip: no {name}");
        return;
    };
    let mut m = Machine::from_board(&flash, embedded(ID).unwrap().for_image(&flash).unwrap()).unwrap();
    m.run_until(&[MAIN_LOOP_M0R006], 600_000_000).unwrap();
    let before = m.map.read(emu_core::Addr::new(0x30_a314), emu_core::Width::Word).unwrap();
    m.run_ticks(5000, 600_000_000).unwrap();
    let after = m.map.read(emu_core::Addr::new(0x30_a314), emu_core::Width::Word).unwrap();
    assert!(after > before, "{before} -> {after}");
    let writes = m.release_writes();
    assert_eq!(writes.len(), 1, "{writes:?}");
    assert_eq!((writes[0].value, writes[0].size, writes[0].pc), (0x2f, 2, Some(0x20_ed4e)));
}
