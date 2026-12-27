//! The HDMI pixel factor and the frame-sync bytes of the capture block.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use super::tests::{read, run};
use super::*;

#[test]
fn the_pixel_factor_follows_the_ratio_flag_and_a_420_avi_not_the_dp_pixel_mode_register() {
    let end = |row: &str| {
        let (_, h) = run(&[row], &Options::default());
        (read(&h, 0xA026_1454, 2), read(&h, 0xA026_14A0, 2))
    };
    assert_eq!(end("hdmi_1080p60_rgb"), (1919, 2199), "factor 1: width 1920, htotal 2200");
    assert_eq!(end("hdmi_4k30_rgb"), (3839, 4399), "factor 1: width 3840, htotal 4400");
    assert_eq!(end("hdmi_4k60_ycbcr444"), (1919, 2199), "ratio 1/40: factor 2");
    assert_eq!(end("hdmi_4k60_ycbcr420"), (1919, 2199), "AVI Y = 3: the record multiplier makes it 2");
}

#[test]
fn the_frame_sync_bytes_of_the_capture_block_are_listed_for_hdmi_and_dp_rows() {
    for (row, base) in [("hdmi_freesync", 0xA026_1400u32), ("dp_freesync", 0xA026_0800)] {
        let (_, h) = run(&[row], &Options::default());
        let owned = h.borrow().plan().owned();
        for off in [0x24, 0x70, 0x71] {
            assert!(owned.contains(&(base + off)), "{row}: {:#x}", base + off);
        }
    }
}
