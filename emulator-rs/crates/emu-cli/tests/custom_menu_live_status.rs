//! The live build tells itself from the plain menu, and what the manager knows of the other copy. Set `MENU_IMAGES` to the
//! folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_sleep_support/mod.rs"]
mod safe_loader_sleep_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::DdcHost;
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, Wake, live, wake};

use emu_osd::log::Entry;
use emu_osd::{OsdMap, hook};

/// Everything drawn on the way into the Status screen.
fn status_texts(monitor: &Monitor) -> Vec<String> {
    let mut k = booted(monitor);
    let log = hook::install(&mut k.run.m, &OsdMap::for_board("dell-up2718q").unwrap()).unwrap();
    enter(&mut k);
    open_screen(&mut k, STATUS);
    k.go("wait 1000");
    log.entries()
        .iter()
        .filter_map(|e| match e {
            Entry::Draw(d) => d.text.clone(),
            _ => None,
        })
        .collect()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn status_tells_an_empty_copy_from_one_that_waits() {
    skip_unless!(live_build());
    let ours = block_slot(COPY_A, 2);
    let mut flipped = block_slot(COPY_B, 3);
    *flipped.last_mut().unwrap() ^= 1;
    for (what, b, wanted) in [
        ("both good", block_slot(COPY_B, 1), "present"),
        ("all 00", vec![0; 0x1_0000], "empty"),
        ("erased", Vec::new(), "empty"),
        ("no header of ours", vec![0x5A; 64], "not usable"),
        ("newer, one bit wrong", flipped, "not usable"),
    ] {
        let texts = status_texts(&stack("fixes", &ours, &b).unwrap());
        let row = format!("Other copy: {wanted}");
        assert!(texts.contains(&row), "{what}: {texts:?}");
        assert!(texts.iter().any(|t| t.starts_with("Custom FW v4")), "{what}: {texts:?}");
        assert!(texts.iter().any(|t| t == "Code: copy A, seq 2"), "{what}");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn status_tells_a_copy_that_was_set_aside() {
    skip_unless!(live_build());
    let mut monitor = stack("fixes", &pack(&code("crash"), COPY_A, 2), &block_slot(COPY_B, 1)).unwrap();
    let seen = boots(&mut monitor, 3);
    assert_eq!(seen.last(), Some(&Saw::Runs('B')), "{seen:?}");
    let texts = status_texts(&monitor);
    assert!(texts.iter().any(|t| t == "Other copy: set aside"), "{texts:?}");
}
