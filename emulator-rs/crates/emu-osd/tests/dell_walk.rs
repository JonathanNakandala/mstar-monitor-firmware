//! The hooks on the draw routine and `ShowWindow` of the Dell UP2718Q while 18 keys walk through its Display menu: the log is
//! the same twice, and every step gives a picture. Ignored by default: it boots a flash dump and skips without one.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_keys::{Driver, Observed, Probe, parse};
use emu_machine::cache::{self, BootTarget};
use emu_osd::log::Entry;
use emu_osd::render::{Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::{OsdMap, hook};
use emu_testkit::repo_file;

const WALK: &str = include_str!("../../emu-keys/scripts/dell_menu_walk.keys");

/// The walk from the cached boot: the entries, with a marker after the settle and after each key, and the focus window at each.
fn walk(image: &[u8]) -> (Vec<Entry>, Vec<Option<u32>>) {
    let mut m = cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
    let map = OsdMap::for_board("dell-up2718q").unwrap();
    let log = hook::install(&mut m, &map).unwrap();
    let probe = Probe { ui_state: map.ui_state, page_var: map.page_var, focus_word: map.focus_word, names: vec![] };
    let mut d = Driver::start(&mut m, probe, 500).unwrap();
    let mut focus = Vec::new();
    for cmd in parse(WALK).unwrap() {
        let mut marks = Vec::new();
        d.exec(&mut m, &cmd, &mut |o| {
            if let Observed::Mark(l, r) = o {
                marks.push((l.to_owned(), r.tick, r.ui, r.focus));
            }
        })
        .unwrap();
        for (label, tick, ui, f) in marks {
            log.push(Entry::Mark { label, tick, ui });
            focus.push(f);
        }
    }
    (log.entries(), focus)
}

#[test]
#[ignore = "boots the Dell stock dump and runs about 73,000 ticks, twice"]
fn the_walk_is_logged_the_same_twice_and_every_step_is_drawn() {
    let Some(img) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let image = emu_core::dump::read(img).unwrap();
    let (entries, _) = walk(&image);
    let moves = entries.iter().filter(|e| matches!(e, Entry::Move { .. })).count();
    eprintln!("MoveWindow calls {moves}");
    assert!(moves > 0, "the MoveWindow hook saw nothing");

    let (again, _) = walk(&image);
    assert_eq!(entries, again, "the hook log replays identically from the same snapshot");

    let res = Resources::from_flash(&image).unwrap();
    let mut r = Renderer::new(&res, 3840, 2160, 0);
    let mut digests = Vec::new();
    r.play(&entries, &mut |_, _, c| digests.push(dump::digest(c)));
    assert_eq!(digests.len(), 19, "the start and one picture per key");
}
