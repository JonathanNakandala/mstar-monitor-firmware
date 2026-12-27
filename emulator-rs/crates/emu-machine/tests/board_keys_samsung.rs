//! The Samsung Odyssey G5 key path (the AP-side SAR ladder, channels 0 and 1) and the boards without one.
//!
//! Default tier: the Samsung events load, each press writes the two ladder channels (0xa0007440, 0xa0007444, 16 bit,
//! level) and cites the decoder; the release writes the idle level; LG, Dough and HP define no events. Ignored tier
//! (needs the git-ignored firmware library, skips when an image is absent): on both builds each press reaches the key
//! code byte of the key handler (1005.3 0x433184, 1012.1 0x436488) and the release puts 0xff back [C run].
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Effect, Mode, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::json;

/// (event, channel 0 level, channel 1 level, code the decoder returns).
const KEYS: [(&str, u32, u32, u8); 6] = [
    ("key_press_code_10", 0x000, 0x3fc, 0x10),
    ("key_press_code_80", 0x1a4, 0x3fc, 0x80),
    ("key_press_code_0c", 0x3fc, 0x37c, 0x0c),
    ("key_press_code_0f", 0x3fc, 0x2a0, 0x0f),
    ("key_press_code_08", 0x3fc, 0x1a4, 0x08),
    ("key_press_code_04", 0x3fc, 0x000, 0x04),
];

fn levels(event: &str) -> Vec<(u32, u32)> {
    let b = embedded("samsung-odyssey-g5").unwrap();
    b.events.events[event]
        .effects
        .iter()
        .map(|e| match e.effect {
            Effect::Write { address, value, width: 2, mode: Mode::Level, .. } => (address, value),
            ref other => panic!("{event}: not a 16-bit level write: {other:?}"),
        })
        .collect()
}

#[test]
fn samsung_presses_drive_the_two_ladder_channels() {
    let b = embedded("samsung-odyssey-g5").unwrap();
    // The six presses, the release and `source_present` and `source_absent`.
    assert_eq!(b.events.events.len(), KEYS.len() + 3);
    for (event, a, c, _) in KEYS {
        assert_eq!(levels(event), vec![(0xa000_7440, a), (0xa000_7444, c)], "{event}");
        for e in &b.events.events[event].effects {
            assert!(e.reads.contains("0x28ab59") && e.reads.contains("0x28b205"), "{event} cites both decoders");
        }
    }
    // The release is the idle ladder (both channels near full scale), not a drop of the levels.
    assert_eq!(levels("key_release_all"), vec![(0xa000_7440, 0x3fc), (0xa000_7444, 0x3fc)]);
}

#[test]
fn boards_without_an_identified_key_route_define_no_events() {
    // LG has the DDC receive events and the code-frame key events (`board_keys_lg.rs`), no other
    // key event; Dough and HP have no events.
    let lg = embedded("lg-28mq780").unwrap();
    let keys: Vec<_> = lg.events.events.keys().filter(|k| k.starts_with("key_")).collect();
    assert_eq!(keys, ["key_press_ir", "key_release_all"]);
    assert!(embedded("hp-u28").unwrap().events.events.is_empty(), "hp-u28");
}

fn image(fragment: &str) -> Option<Vec<u8>> {
    let mut stack = vec![repo_file("firmware-library/mstar/mst9u4")?];
    while let Some(dir) = stack.pop() {
        for e in std::fs::read_dir(&dir).ok()?.flatten() {
            let path = e.path();
            let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("").to_owned();
            if path.is_dir() {
                stack.push(path);
            } else if name.contains(fragment)
                && name.contains("update-image")
                && path.extension().is_some_and(|x| x == "bin")
            {
                return emu_core::dump::read(path).ok();
            }
        }
    }
    eprintln!("skip: no image {fragment}");
    None
}

#[test]
#[ignore = "boots 121M to 135M instructions on library images"]
fn presses_reach_the_key_code_byte_on_both_builds() {
    for (fragment, byte) in
        [("samsung-odyssey-g5-lc34g55t_1005.3", 0x43_3184u32), ("samsung-odyssey-g5-lc34g55t_1012.1", 0x43_6488)]
    {
        let Some(img) = image(fragment) else { continue };
        let mut m = cache::booted(&img, "samsung-odyssey-g5", &BootTarget::MAIN_LOOP).unwrap();
        let snap = m.snapshot();
        for (event, _, _, code) in KEYS {
            m.restore(&snap).unwrap();
            let list = [(500, event), (2500, "key_release_all")];
            let entries: Vec<_> = list.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
            let text = json!({"schema": "emu.events/1", "events": entries}).to_string();
            m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
            let mut s = Session::attach(&mut m, false).unwrap();
            let mut seen = vec![];
            for _ in 0..100 {
                assert_eq!(s.run(&mut m, 50).unwrap(), RunEnd::Time);
                seen.push(m.read_memory(byte, 1).unwrap()[0]);
            }
            assert!(seen.contains(&code), "{fragment} {event}: key code byte values {seen:02x?}");
            assert!(seen.iter().all(|v| *v == 0xff || *v == code), "{fragment} {event}: {seen:02x?}");
            assert_eq!(*seen.last().unwrap(), 0xff, "{fragment} {event}: released");
        }
    }
}
