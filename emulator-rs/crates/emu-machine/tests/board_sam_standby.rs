//! The Samsung G5 powers down by itself when no source is present. With `hooks.standby` a session returns from
//! that routine instead of ending as `stuck` at its final `bt.j` to itself. Skips without the library images.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::{RunEnd, Session};
use emu_testkit::repo_file;

const DIR: &str = "firmware-library/mstar/mst9u4/samsung-odyssey-g5-lc34g55t/samsung-odyssey-g5-lc34g55t_";

fn runs_past_the_power_down(name: &str) {
    let Some(path) = repo_file(&format!("{DIR}{name}.bin")) else { return };
    let image = emu_core::dump::read(path).unwrap();
    let mut m = cache::booted(&image, "samsung-odyssey-g5", &BootTarget::MAIN_LOOP).unwrap();
    let mut s = Session::attach(&mut m, true).unwrap();
    // Without the hook the run stops between session ticks 132,000 and 134,000 (1005.3).
    assert_eq!(s.run(&mut m, 140_000).unwrap(), RunEnd::Time, "{name}");
    assert!(!s.standby_calls().is_empty(), "{name}: the power-down routine was reached");
}

#[test]
#[ignore = "boots a library image and runs 140,000 ticks"]
fn samsung_1005_3_without_a_source_runs_past_its_power_down() {
    runs_past_the_power_down("1005.3_update-image_2b4d48988693");
}

#[test]
#[ignore = "boots a library image and runs 140,000 ticks"]
fn samsung_1012_1_without_a_source_runs_past_its_power_down() {
    runs_past_the_power_down("1012.1_update-image_08085c409172");
}
