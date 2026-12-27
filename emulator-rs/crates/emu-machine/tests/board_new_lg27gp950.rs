//! The LG 27GP950 update image is told apart from the 28MQ780 and boots into its application. Skips when
//! the image is absent (git-ignored).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::*;
use emu_testkit::repo_file;

const IMAGE: &str =
    "firmware-library/extracted/27gp950/Scaler/27GP950_MSTAR_MST9W00V4_V4.4.0_0x3A35F468_shae20ba19_220124.bin";

fn image() -> Option<Vec<u8>> {
    emu_core::dump::read(repo_file(IMAGE)?).ok()
}

#[test]
fn the_image_is_detected_as_the_27gp950_only() {
    let Some(image) = image() else { return };
    match Board::detect_embedded(&image).unwrap() {
        Decision::Matched(m) => assert_eq!(m.board, "lg-27gp950"),
        other => panic!("{other:?}"),
    }
}

const MAIN_LOOP: u32 = 0x25_ffee;

#[test]
#[ignore = "boots about 110 M instructions"]
fn it_reaches_the_main_loop_strictly_with_the_quirk() {
    let Some(image) = image() else { return };
    let mut m = Machine::from_board(&image, embedded("lg-27gp950").unwrap()).unwrap();
    assert!(!m.is_learning());
    assert_eq!(m.run_until(&[MAIN_LOOP], 600_000_000).unwrap(), MAIN_LOOP);
    assert!(m.interrupts() > 0);
    assert_eq!(m.quirk_log().len(), 1);
}

#[test]
#[ignore = "boots about 105 M instructions"]
fn without_the_quirk_it_stops_on_the_divide() {
    let Some(image) = image() else { return };
    let mut m = Machine::from_board(&image, embedded("lg-27gp950").unwrap().without_quirks()).unwrap();
    let err = m.run_until(&[MAIN_LOOP], 600_000_000).unwrap_err().to_string();
    assert!(err.contains("division by zero"), "{err}");
}
