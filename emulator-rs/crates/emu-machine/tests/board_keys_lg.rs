//! The LG 28MQ780 code frame (the `sequence` write mode) and the Samsung G5 menu cursor.
//!
//! Default tier: the LG profile's two events (`key_press_ir`, `key_release_all`), their fields and citations; the other
//! boards gained no events. Ignored tier (needs the git-ignored firmware library, skips when an image is absent):
//! LG, the key id of a frame reaches the decoder's out byte `0x4283cc` and the byte goes back to 0xff on the release, and
//! the key is dropped at the gate byte `0x544a3a` (0: no key handling); Samsung 1005.3, the cursor byte `0x4cea6c` moves
//! with the codes 0x0f and 0x0c only once the menu flag `0x4cea6b` is 1 (a poke: nothing in the emulator sets it).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{After, Effect, Machine, RunEnd, Session, embedded};
use emu_testkit::repo_file;
use serde_json::json;

#[test]
fn lg_defines_the_code_frame_events() {
    let b = embedded("lg-28mq780").unwrap();
    let press = &b.events.events["key_press_ir"].effects;
    assert_eq!(press.len(), 1);
    match &press[0].effect {
        Effect::Sequence { address, values, width, after, .. } => {
            assert_eq!((*address, *width, *after), (0xa000_7b51, 1, After::Cycle));
            assert_eq!(values, &[4, 0xf4, 0, 0], "byte 0 is 4, byte 1 completes the table entry 0x04f4, byte 2 the id");
        }
        other => panic!("not a sequence: {other:?}"),
    }
    assert!(press[0].reads.contains("0x25ff86") && press[0].reads.contains("0x2827db"), "{}", press[0].reads);
    let release = &b.events.events["key_release_all"].effects;
    assert!(matches!(release[0].effect, Effect::Release { address: 0xa000_7b51, width: 1, mask: None }));
}

#[test]
fn the_other_boards_gained_no_sequence_events() {
    for id in ["samsung-odyssey-g5", "dough-spectrum-one", "hp-u28", "ktc-m27p20p", "cooler-master-gp27u"] {
        let b = embedded(id).unwrap();
        assert!(
            b.events.events.values().flat_map(|d| &d.effects).all(|c| !matches!(c.effect, Effect::Sequence { .. }))
        );
    }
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

/// Boots to the main loop, pokes `pokes`, attaches the schedule and samples `watch` (1 byte each) every 100 ticks.
fn walk(
    img: &[u8],
    board: &str,
    pokes: &[(u32, u8)],
    entries: &[(u64, &str, Option<Vec<u8>>)],
    watch: &[u32],
) -> Vec<Vec<u8>> {
    let mut m: Machine = cache::booted(img, board, &BootTarget::MAIN_LOOP).unwrap();
    for (a, v) in pokes {
        m.write_memory(*a, &[*v]).unwrap();
    }
    let list: Vec<_> = entries
        .iter()
        .map(|(t, e, p)| match p {
            Some(p) => json!({"at": {"ticks": t}, "event": e, "payload": p}),
            None => json!({"at": {"ticks": t}, "event": e}),
        })
        .collect();
    let text = json!({"schema": "emu.events/1", "events": list}).to_string();
    m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
    let mut s = Session::attach(&mut m, false).unwrap();
    let mut seen = vec![];
    for _ in 0..45 {
        assert_eq!(s.run(&mut m, 100).unwrap(), RunEnd::Time);
        seen.push(watch.iter().map(|a| m.read_memory(*a, 1).unwrap()[0]).collect());
    }
    seen
}

#[test]
#[ignore = "boots the LG image to its main loop"]
fn lg_key_ids_reach_the_decoder_while_the_gate_is_closed() {
    let Some(img) = image("lg-28mq780_3.03") else { return };
    // 0x4283cc: the key id the decoder returned; 0x544a3a: the gate byte of 0x2db66d; 0x5376b7: frame byte 2.
    let watch = [0x42_83cc, 0x54_4a3a, 0x53_76b7];
    for id in [1u8, 4, 0x44] {
        let entries = [(1000, "key_press_ir", Some(vec![4, 0xf4, id, 0])), (5000, "key_release_all", None)];
        let seen = walk(&img, "lg-28mq780", &[], &entries, &watch);
        let held = seen.iter().position(|s| s[0] == id).unwrap_or_else(|| panic!("id {id}: {seen:02x?}"));
        assert!(seen.iter().filter(|s| s[0] == id).all(|s| s[2] == id), "the frame byte 2 is the id");
        assert!(seen.iter().all(|s| s[0] == id || s[0] == 0xff), "id {id}: only the id or 0xff");
        assert_eq!(seen[held][1], 0, "the gate byte is 0 while the key is down: the key itself is dropped");
        assert_eq!(seen.last().unwrap()[0], 0xff, "released: the decoder's out byte is back to 0xff");
    }
    // The gate opens by itself (the application's first power-on step), with or without a key; after it the code
    // frame is not read again within the run [C run, hooks on 0x25ff86 in an earlier study].
    let none = walk(&img, "lg-28mq780", &[], &[], &watch);
    assert!(none.iter().all(|s| s[0] == 0xff), "no events, no key id");
    assert!(none.first().is_some_and(|s| s[1] == 0) && none.last().is_some_and(|s| s[1] == 1), "{none:?}");
}

#[test]
#[ignore = "boots the Samsung 1005.3 image to its main loop"]
fn samsung_codes_move_the_cursor_only_with_the_menu_flag() {
    let Some(img) = image("samsung-odyssey-g5-lc34g55t_1005.3") else { return };
    // 0x4cea6c: cursor, 0x4cea6b: menu flag, 0x4cebe7: low byte of the mode word (0 = no mode ever requested).
    let watch = [0x4c_ea6c, 0x4c_ea6b, 0x4c_ebe7];
    let press = |e| [(500, e, None), (3000, "key_release_all", None)];
    let cursor = |seen: &[Vec<u8>]| seen.iter().map(|s| s[0]).collect::<Vec<_>>();
    let flag = [(0x4c_ea6b, 1)];
    let up = cursor(&walk(&img, "samsung-odyssey-g5", &flag, &press("key_press_code_0f"), &watch));
    assert!(up.starts_with(&[0]) && up.contains(&4), "code 0f counts up: {up:?}");
    assert!(up.windows(2).all(|w| w[1] == (w[0] + 1) % 5 || w[1] == w[0]), "by one, modulo 5: {up:?}");
    let down = cursor(&walk(&img, "samsung-odyssey-g5", &flag, &press("key_press_code_0c"), &watch));
    assert!(down.windows(2).all(|w| w[1] == (w[0] + 4) % 5 || w[1] == w[0]), "code 0c counts down: {down:?}");
    assert!(down.contains(&4) && down.contains(&1), "{down:?}");
    let other = cursor(&walk(&img, "samsung-odyssey-g5", &flag, &press("key_press_code_04"), &watch));
    assert!(other.iter().all(|c| *c == 0), "code 04 does not move it: {other:?}");
    for e in ["key_press_code_0f", "key_press_code_0c"] {
        let seen = walk(&img, "samsung-odyssey-g5", &[], &press(e), &watch);
        assert!(seen.iter().all(|s| s == &vec![0, 0, 0]), "{e}: without the flag nothing moves: {seen:?}");
    }
}
