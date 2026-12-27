//! On the Dell UP2718Q: input events (power key, menu key, cable detect, lane lock) and what the application does
//! with them. Ignored tier: boots the stock dump (`firmware-library/UP2718Q-full-1.bin`; skips with a message when
//! absent).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::stock_image;
use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session};
use serde_json::json;

/// UI state byte, key index byte (8 = none), AP power request byte.
const UI: u32 = 0x46_E088;
const KEY_INDEX: u32 = 0x46_E0CA;
const POWER_REQ: u32 = 0x46_BAE0;

fn booted(image: &[u8]) -> Machine {
    cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap()
}

fn byte(m: &Machine, a: u32) -> u8 {
    m.read_memory(a, 1).unwrap()[0]
}

struct Seen {
    end: RunEnd,
    ui: Vec<u8>,
    keys: Vec<u8>,
    req: u8,
    standby: Option<u32>,
}

/// Runs `entries` (event ticks) from the snapshot for `ticks` session ticks, sampling every 250.
fn run(m: &mut Machine, snap: &[u8], entries: &[(u64, &str)], ticks: u32) -> Seen {
    m.restore(snap).unwrap();
    let list: Vec<_> = entries.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
    let text = json!({"schema": "emu.events/1", "events": list}).to_string();
    m.attach_events(&Schedule::parse(&text, &m.board().id, &m.board().events).unwrap()).unwrap();
    let mut s = Session::attach(m, false).unwrap();
    let mut seen = Seen { end: RunEnd::Time, ui: vec![], keys: vec![], req: 0, standby: None };
    for _ in 0..ticks / 250 {
        seen.end = s.run(m, 250).unwrap();
        seen.ui.push(byte(m, UI));
        seen.keys.push(byte(m, KEY_INDEX));
        seen.req = byte(m, POWER_REQ);
        if seen.end != RunEnd::Time {
            break;
        }
    }
    seen.standby = s.standby_calls().first().copied();
    seen
}

fn with_dell(test: impl FnOnce(&mut Machine, &[u8])) {
    let Some(image) = stock_image() else { return };
    let mut m = booted(&image);
    let snap = m.snapshot();
    test(&mut m, &snap);
}

#[test]
#[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
fn the_power_key_requests_standby_and_without_it_there_is_none() {
    with_dell(|m, snap| {
        let idle = run(m, snap, &[(0, "source_plug_dp1")], 30_000);
        assert_eq!((idle.end, idle.standby), (RunEnd::Time, None), "a held source never reaches standby");
        let p = run(m, snap, &[(0, "source_plug_dp1"), (9000, "key_press_power"), (9400, "key_release_all")], 30_000);
        assert_eq!(p.end, RunEnd::Standby, "the power key leads to the standby routine");
        assert_eq!(p.req, 2, "through the power request byte 0x46bae0 = 2");
        assert!(p.standby.is_some_and(|t| t < 14_000), "{:?}", p.standby);
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
fn the_menu_key_opens_the_osd() {
    with_dell(|m, snap| {
        let idle = run(m, snap, &[(0, "source_plug_dp1")], 14_000);
        assert!(idle.ui.iter().rev().take(8).all(|u| *u == 0x10), "the picture state without a key: {:?}", idle.ui);
        let k = run(m, snap, &[(0, "source_plug_dp1"), (9000, "key_press_menu"), (9500, "key_release_all")], 14_000);
        assert_eq!(k.ui.last(), Some(&0x17), "the menu key opens the menu page (UI 0x17): {:?}", k.ui);
        assert_eq!(k.end, RunEnd::Time);
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
fn cable_detect_changes_the_state_only_when_the_signal_goes_too() {
    with_dell(|m, snap| {
        let c = run(m, snap, &[(0, "source_plug_dp1"), (9000, "cable_unplug_dp1")], 20_000);
        assert_eq!(c.ui.last(), Some(&0x10), "the cable bytes alone leave the held picture: {:?}", c.ui);
        let mut gone = vec![(0, "source_plug_dp1"), (9000, "cable_unplug_dp1"), (9000, "source_unplug_dp1")];
        let b = run(m, snap, &gone, 70_000);
        assert_eq!((b.end, b.standby), (RunEnd::Time, None), "no cable: UI state 6 and no standby request");
        assert_eq!(b.ui.last(), Some(&6), "{:?}", b.ui);
        gone.extend([(16_000, "cable_plug_dp1"), (16_000, "source_plug_dp1")]);
        let r = run(m, snap, &gone, 40_000);
        assert_eq!(r.ui.last(), Some(&0x10), "plugged back: the picture returns: {:?}", r.ui);
    });
}

#[test]
#[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
fn losing_lane_lock_walks_to_standby_like_an_unplug_and_a_short_loss_does_not() {
    with_dell(|m, snap| {
        let lost = run(m, snap, &[(0, "source_plug_dp1"), (9000, "lane_lock_lost_dp1")], 45_000);
        assert_eq!(lost.end, RunEnd::Standby, "{:?}", lost.ui);
        assert_eq!(lost.req, 1, "the standby request byte");
        assert!(lost.ui.windows(2).any(|w| w == [0x03, 0x02]), "the no-signal states 3 then 2: {:?}", lost.ui);
        let blip = [(0, "source_plug_dp1"), (9000, "lane_lock_lost_dp1"), (9100, "lane_lock_regained_dp1")];
        let b = run(m, snap, &blip, 45_000);
        assert_eq!((b.end, b.standby), (RunEnd::Time, None), "{:?}", b.ui);
    });
}
