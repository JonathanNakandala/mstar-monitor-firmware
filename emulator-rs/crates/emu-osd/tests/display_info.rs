//! On the Dell UP2718Q: Others > Display Info rendered from the stock dump. The page's window (734, a child of the never-logged
//! window 347) must sit at the block origin plus its record, so its own fills cover the Others list underneath; before, the old
//! row arrows (">") and value fills showed through the labels ("Inpu >Sou"). Ignored tier: boots the stock dump, skips without it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Observed, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_osd::log::Entry;
use emu_osd::render::{Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::{OsdMap, hook};
use emu_testkit::repo_file;

/// Settle, open the shortcut bar and the main menu, eight downs to Others, enter it, enter Display Info (focus 735).
const SCRIPT: &str = "plug\nwait 9000\nmark settled\ntap ok\ntap ok\ntap down\ntap down\ntap down\ntap down\ntap down\ntap down\ntap down\ntap down\ntap ok\ntap ok\n";
/// The pixel digest of the end picture, equal in Rust and in the reference emulator; the broken picture was `ece04121...`.
const FINAL: &str = "4f10a9c693b31291f1697f74da1ba87a6d3a3d58dc28a0d3ba57c9b5dc45c011";

#[test]
#[ignore = "boots the Dell stock dump and runs about 55,000 ticks"]
fn display_info_labels_are_clean_and_the_oracle_agrees() {
    let Some(img) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(img).unwrap();
    let mut m = cache::booted(&image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let log = hook::install(&mut m, &map).unwrap();
    let probe = Probe { ui_state: map.ui_state, page_var: map.page_var, focus_word: map.focus_word, names: vec![] };
    let mut d = Driver::start(&mut m, probe, 500).unwrap();
    for cmd in parse(SCRIPT).unwrap() {
        let mut marks = Vec::new();
        d.exec(&mut m, &cmd, &mut |o| {
            if let Observed::Mark(l, r) = o {
                marks.push((l.to_owned(), r.tick, r.ui));
            }
        })
        .unwrap();
        for (label, tick, ui) in marks {
            log.push(Entry::Mark { label, tick, ui });
        }
    }
    let entries = log.entries();
    let res = Resources::from_flash(&image).unwrap();
    let mut r = Renderer::new(&res, 3840, 2160, 0);
    r.play(&entries, &mut |_, _, _| {});
    let fin = dump::digest(&r.canvas);
    assert_eq!(fin, FINAL, "end picture of the Display Info page");
}
