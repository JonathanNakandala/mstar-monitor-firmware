//! The stubbed Secure R2: the Dough builds pass their ready wait with the quirk
//! switched off, asking the one listed request. The boot tests need the firmware library's images.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

use emu_machine::{Machine, R2_IRQ, embedded};
use std::path::Path;

const BOARD: &str = "dough-spectrum-one";
const RELEASE: u32 = 0xA020_1D00;

fn image(build: &str) -> Option<Vec<u8>> {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../firmware-library/mstar/mst9u4/dough-spectrum-one");
    let prefix = format!("dough-spectrum-one_{build}_update-image_");
    let entry = std::fs::read_dir(dir)
        .ok()?
        .filter_map(Result::ok)
        .find(|e| e.file_name().to_string_lossy().starts_with(&prefix))?;
    emu_core::dump::read(entry.path()).ok()
}

#[test]
fn only_dough_has_the_stub_and_it_says_nothing_before_a_release() {
    let blank = vec![0xff; 0x0100_0000];
    let mut m = Machine::from_board(&blank, embedded("dell-up2718q").unwrap()).unwrap();
    m.write_memory(RELEASE, &[0x2f]).unwrap();
    assert!(!m.r2_ready() && m.r2_requests().is_empty());
    assert!(embedded("dell-up2718q").unwrap().devices.iter().all(|d| d.kind != "r2-stub"));
    assert!(embedded(BOARD).unwrap().devices.iter().any(|d| d.kind == "r2-stub"));
    assert_eq!(R2_IRQ, 0x31);
}

/// Boots without the quirk and makes 40 more passes of the main loop.
fn boots(build: &str) {
    let Some(img) = image(build) else {
        eprintln!("skipped: no image of {build}");
        return;
    };
    let mut m = Machine::from_board(&img, embedded(BOARD).unwrap().without_quirks()).unwrap();
    let main_loop = m.main_loop().unwrap();
    let run = m.run_until(&[main_loop], 1_500_000_000);
    let seen = format!("ready {} release {:?} requests {:?}", m.r2_ready(), m.release_writes().len(), m.r2_requests());
    run.unwrap_or_else(|e| panic!("{build}: {e}; {seen}"));
    assert_eq!(m.cpu.pc, main_loop, "{build}: at instruction {}; {seen}", m.cpu.icount);
    assert!(m.quirk_log().is_empty(), "{build}");
    for pass in 0..40 {
        m.run_until(&[main_loop], 50_000_000).unwrap_or_else(|e| panic!("{build}: pass {pass}: {e}"));
        assert_eq!(m.cpu.pc, main_loop, "{build}: pass {pass}");
    }
    assert!(m.r2_ready(), "{build}");
    let requests = m.r2_requests();
    eprintln!("{build}: main loop at instruction {}; {requests:x?}", m.cpu.icount);
    let [first] = requests.as_slice() else { panic!("{build}: {requests:x?}") };
    assert_eq!((first.command, first.argument, first.acknowledged), (1, 0x131, Some("dough-start-request")), "{build}");
}

#[test]
#[ignore = "boots one Dough build"]
fn dc9_101_boots_without_the_quirk() {
    boots("es07dc9-101");
}

#[test]
#[ignore = "boots all 13 Dough builds"]
fn every_build_boots_without_the_quirk() {
    for build in &embedded(BOARD).unwrap().builds {
        boots(&build.id);
    }
}
