//! The live build of the Custom menu (`firmware/livecal`): data sent over DDC/CI reaches the scaler exactly as the
//! same data stored in flash does, follows stock's reloads, and a bad message changes nothing. Set `MENU_IMAGES` to the
//! folder holding `fixes.bin`. Emulator only; what the registers do to the light is not shown here.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_live_support;
mod custom_menu_message_support;
mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_live_support::*;
use custom_menu_message_support::*;
use custom_menu_source::*;
use custom_menu_support::*;
use emu_machine::DdcHost;
use emu_testkit::skip_unless;

fn live_and_stored(mode: u8) {
    let block = shaped(defaults(), mode, 5);
    let mut k = armed_in(&skip_unless!(live_build()), mode);
    assert_eq!(
        status(&mut k),
        Status {
            error: 0,
            state: 1,
            mode,
            hdr: true,
            shown: true,
            applied: false,
            source: SOURCE_NONE,
            start_mode: 0,
            loads: status(&mut k).loads,
            crc: 0,
            commits: 0,
            stages: NEUTRAL,
            backlight: if mode == 2 { 64 } else { 0 },
            strength: 50,
        }
    );
    let without = picture(&mut k, |k| again(k, mode));
    picture(&mut k, |k| {
        let messages = update(k, DEFAULTS, &defaults(), &block);
        eprintln!("mode {mode}: {messages} messages");
    });
    let now = status(&mut k);
    assert_eq!((now.source, now.crc, now.applied, now.commits), (LIVE, crc_of(&block), true, 1), "{now:?}");
    assert!(now.loads >= 1, "stock has loaded its tables since");
    // The same way in as below: a few enable bits are written by read and modify, so the way in shows in the writes.
    let sent = picture(&mut k, |k| again(k, mode));
    assert!(sent.0 != without.0, "the data changes registers");
    let mut k = custom_with(&skip_unless!(stored(&[(COPIES[0], &block)])), HDR10, &[]);
    mode_to(&mut k, mode);
    let from_flash = picture(&mut k, |k| again(k, mode));
    same(&sent, &from_flash, "live against stored");
    arm(&mut k);
    let now = status(&mut k);
    assert_eq!((now.source, now.crc, now.applied), (COPY_A_USED, crc_of(&block), true), "{now:?}");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn reference_is_the_same_live_and_stored() {
    live_and_stored(2);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn zoned_reference_is_the_same_live_and_stored() {
    live_and_stored(3);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pleasing_is_the_same_live_and_stored() {
    live_and_stored(4);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_part_changes_only_its_part_and_drop_gives_the_first_picture_back() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    let before = picture(&mut k, |k| again(k, 2));
    let first = shaped(defaults(), 2, 5);
    update(&mut k, DEFAULTS, &defaults(), &first);
    k.go("wait 8000");
    let mut second = first.clone();
    second[64 + 8] ^= 0x40; // one matrix value
    let second = seal(second);
    let sent = picture(&mut k, |k| assert_eq!(update(k, ACTIVE_DATA, &first, &second), 3, "begin, one chunk, commit"));
    let whole = picture(&mut k, |k| {
        update(k, DEFAULTS, &defaults(), &second);
    });
    same(&sent, &whole, "a part on top against the whole");
    let dropped = picture(&mut k, |k| assert_eq!(command(k, DROP, &[])[1], 0));
    same(&dropped, &before, "dropped against never sent");
    assert_eq!((status(&mut k).source, status(&mut k).crc), (SOURCE_NONE, 0));
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn cut_wrong_and_repeated_messages_leave_the_data_in_force() {
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    let good = shaped(defaults(), 2, 5);
    let other = shaped(defaults(), 2, 9);
    update(&mut k, DEFAULTS, &defaults(), &good);
    k.go("wait 8000");
    let quiet = loads(&mut k, |k| {
        let crc = crc_of(&other).to_be_bytes();
        let parts = changes(&defaults(), &other);
        assert_eq!(command(k, DATA, &chunk(0, &[1]))[1], 1, "data without a begin");
        assert_eq!(command(k, COMMIT, &crc)[1], 1, "commit without a begin");
        assert_eq!(begin_with(k, 2, 0), 4, "no such base");
        // Cut: the last chunk never comes.
        begin_with(k, DEFAULTS, crc_of(&other));
        for (at, data) in &parts[..parts.len() - 1] {
            assert_eq!(command(k, DATA, &chunk(*at, data))[1], 0);
        }
        assert_eq!(command(k, COMMIT, &crc)[1], 6, "cut");
        assert_eq!(command(k, COMMIT, &crc)[1], 1, "over with the first refusal");
        // Whole, but the commit names another CRC than the begin; and out of range.
        begin_with(k, DEFAULTS, 1);
        assert_eq!(command(k, COMMIT, &crc)[1], 6, "another CRC");
        begin_with(k, DEFAULTS, 1);
        assert_eq!(command(k, DATA, &chunk(LENGTH, &[1]))[1], 3, "past the end");
        assert_eq!(command(k, DATA, &chunk(LENGTH - 1, &[1, 2]))[1], 3, "across the end");
        assert_eq!(command(k, DATA, &[0, 0])[1], 2, "no bytes");
        assert_eq!(command(k, COMMIT, &[1, 2])[1], 2, "a short commit");
        assert_eq!(command(k, 14, &[])[1], 7, "unknown command");
        // A good CRC over values the firmware does not take: a matrix value of 5000, a falling curve, a set room word.
        for (at, value) in [(64 + 8, 5000_u16), (64 + 988 + 4 + 2, 0xFF00), (24, 1)] {
            let mut bad = other.clone();
            bad[at..at + 2].copy_from_slice(&value.to_le_bytes());
            let bad = seal(bad);
            begin_with(k, DEFAULTS, crc_of(&bad));
            for (at, data) in changes(&defaults(), &bad) {
                assert_eq!(command(k, DATA, &chunk(at, &data))[1], 0);
            }
            assert_eq!(command(k, COMMIT, &crc_of(&bad).to_be_bytes())[1], 6, "value at {at}");
        }
        // A damaged message: its own checksum is wrong. The chunk is not taken.
        begin_with(k, ACTIVE_DATA, crc_of(&good));
        let payload = [vec![OPCODE, DATA], chunk(64 + 8, &[0xFF, 0x03])].concat();
        let mut message = vec![0x80 | payload.len() as u8];
        message.extend(&payload);
        message.push(message.iter().fold(0x6E ^ 0x51, |s, &b| s ^ b) ^ 0x10);
        let reply = DdcHost::new(&mut k.run.m, &[]).send_frame(&message, &payload[..2], 0, 2).unwrap();
        assert_eq!(reply.data()[1], 2, "checksum");
        assert_eq!(status(k).state, 2, "still receiving");
        k.go("wait 5000");
    });
    assert!(quiet.is_empty(), "stock loaded nothing");
    let now = status(&mut k);
    assert_eq!((now.source, now.crc, now.applied, now.commits), (LIVE, crc_of(&good), true, 1), "{now:?}");
    // Every message twice, and the chunks backwards: the same result, one change.
    let crc = crc_of(&other).to_be_bytes();
    begin_with(&mut k, DEFAULTS, 77);
    begin_with(&mut k, DEFAULTS, crc_of(&other));
    for (at, data) in changes(&defaults(), &other).iter().rev() {
        for _ in 0..2 {
            assert_eq!(command(&mut k, DATA, &chunk(*at, data))[1], 0);
        }
    }
    assert_eq!([command(&mut k, COMMIT, &crc)[1], command(&mut k, COMMIT, &crc)[1]], [0, 0]);
    k.go("wait 8000");
    let now = status(&mut k);
    assert_eq!((now.source, now.crc, now.applied, now.commits), (LIVE, crc_of(&other), true, 2), "{now:?}");
}

/// What stock loads after each change of the source, the input and the mode, with `block` in force. Every step must also
/// be the same whether the data is live or stored.
fn through_changes(k: &mut Keys, expect: u8, block: &[u8]) -> Vec<(&'static str, Picture)> {
    let mut out = Vec::new();
    let mut loads = status(k).loads;
    let mut fine = |k: &mut Keys, what: &str| {
        let now = status(k);
        assert_eq!((now.source, now.crc, now.applied), (expect, crc_of(block), true), "{what}: {now:?}");
        assert!(now.loads > loads, "{what}: the load is counted");
        loads = now.loads;
    };
    out.push(("metadata", picture(k, |k| plug(k, HDR10, &metadata(P3, 1000, 1000, 400)))));
    fine(k, "metadata");
    plug(k, r#"{"timing":"cta:97"}"#, &[]);
    k.go("wait 20000");
    let sdr = status(k);
    assert!(!sdr.hdr && !sdr.shown && !sdr.applied && sdr.source == expect, "SDR: {sdr:?}");
    for (what, signal) in
        [("SDR and back", HDR10), ("timing", r#"{"timing":"cta:93","hdr":"hdr10","colorimetry":"bt2020"}"#)]
    {
        let seen = picture(k, |k| {
            plug(k, signal, &[]);
            k.go("wait 20000");
        });
        out.push((what, seen));
        fine(k, what);
    }
    out.push(("Pleasing", picture(k, |k| mode_to(k, 4))));
    fine(k, "Pleasing");
    out.push(("Reference", picture(k, |k| mode_to(k, 2))));
    fine(k, "Reference");
    out
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn live_data_is_back_after_every_reload_of_stock() {
    let block = shaped(shaped(defaults(), 2, 5), 4, 7);
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    update(&mut k, DEFAULTS, &defaults(), &block);
    k.go("wait 8000");
    let live = through_changes(&mut k, LIVE, &block);
    let mut k = armed_in(&skip_unless!(stored(&[(COPIES[0], &block)])), 2);
    for ((what, a), (_, b)) in live.iter().zip(through_changes(&mut k, COPY_A_USED, &block)) {
        same(a, &b, what);
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn live_data_is_back_after_an_input_change() {
    let block = shaped(defaults(), 2, 5);
    let there_and_back = |k: &mut Keys, source: u8| {
        // The source is on 0x10; nothing is on 0x0F.
        set(k, 0x60, 0x0F);
        k.go("wait 10000");
        let now = status(k);
        assert_eq!((now.source, now.hdr, now.applied), (source, false, false), "{now:?}");
        let back = picture(k, |k| {
            set(k, 0x60, 0x10);
            k.go("wait 10000");
        });
        let now = status(k);
        assert_eq!((now.source, now.crc, now.applied), (source, crc_of(&block), true), "{now:?}");
        back
    };
    let mut k = armed_in(&skip_unless!(live_build()), 2);
    update(&mut k, DEFAULTS, &defaults(), &block);
    k.go("wait 8000");
    let live = there_and_back(&mut k, LIVE);
    let mut k = armed_in(&skip_unless!(stored(&[(COPIES[0], &block)])), 2);
    same(&live, &there_and_back(&mut k, COPY_A_USED), "input change and back");
}
