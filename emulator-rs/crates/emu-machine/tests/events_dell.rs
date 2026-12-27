//! On the Dell UP2718Q: the harness path (attach and detach the 4K60 signal by hand) and the event path (the same
//! two moves as scheduled events) give the same standby arrival. Ignored tier: boots the stock dump (needs
//! `firmware-library/UP2718Q-full-1.bin`; skips with a message when absent).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::stock_image;
use emu_machine::cache::{self, BootTarget};
use emu_machine::events::Schedule;
use emu_machine::{Machine, RunEnd, Session, digest};
use serde_json::json;

fn booted(image: &[u8]) -> Machine {
    cache::booted(image, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap()
}

fn schedule(m: &Machine, entries: &[(u64, &str)]) -> Schedule {
    let list: Vec<_> = entries.iter().map(|(t, e)| json!({"at": {"ticks": t}, "event": e})).collect();
    Schedule::parse(&json!({"schema": "emu.events/1", "events": list}).to_string(), &m.board().id, &m.board().events)
        .unwrap()
}

const UNPLUG_AT: u64 = 8000;
/// The key code map the menu path reaches (`emu menu` PATH, listing label plus 0x3800).
const KEY_CODE_MAP: u32 = 0x28_4BE2;

#[test]
#[ignore = "boots the Dell stock dump and runs tens of thousands of ticks"]
fn unplugging_by_event_equals_the_harness_unplug() {
    let Some(image) = stock_image() else { return };
    let mut m = booted(&image);
    let snap = m.snapshot();
    // Harness path (before): attach the rows, run, detach them by hand, run on.
    m.attach_signal(&emu_devices::inputsignal::displayport_4k60());
    let mut s = Session::attach(&mut m, false).unwrap();
    assert_eq!(s.run(&mut m, UNPLUG_AT as u32).unwrap(), RunEnd::Time, "with a signal there is no standby");
    m.detach_signal();
    let by_hand = (s.run(&mut m, 40_000).unwrap(), s.standby_calls());
    let by_hand_state = (digest(&m.state_fields_with(false, true)), m.cpu.icount);
    // Event path: the same two moves as scheduled events on the same snapshot.
    m.restore(&snap).unwrap();
    let sch = schedule(&m, &[(0, "source_plug_dp1"), (UNPLUG_AT, "source_unplug_dp1")]);
    m.attach_events(&sch).unwrap();
    let mut s = Session::attach(&mut m, false).unwrap();
    let by_event = (s.run(&mut m, 48_000).unwrap(), s.standby_calls());
    assert_eq!(by_event.0, RunEnd::Standby);
    assert_eq!(by_event.1, by_hand.1, "the same standby arrival tick (27,208 in the recorded run)");
    assert_eq!((digest(&m.state_fields_with(false, true)), m.cpu.icount), by_hand_state, "and the same state");
    assert_eq!(m.events_fired().len(), 2);
    // Earlier work pinned the recorded numbers: the new events and the machine-layer changes leave the parity run alone.
    assert_eq!((by_event.1.first().copied(), m.cpu.icount), (Some(27_208), 340_754_960));
}

#[test]
#[ignore = "boots the Dell stock dump and runs a few thousand ticks"]
fn a_key_press_event_reaches_the_key_code_map() {
    let Some(image) = stock_image() else { return };
    let mut m = booted(&image);
    let snap = m.snapshot();
    let hits = std::rc::Rc::new(std::cell::Cell::new(0u32));
    let counter = std::rc::Rc::clone(&hits);
    m.cpu.add_hook(
        KEY_CODE_MAP,
        Box::new(move |_, _| {
            counter.set(counter.get() + 1);
            Ok(emu_aeon_exec::HookAction::Run)
        }),
    );
    let run = |m: &mut Machine, with_events: bool| {
        m.restore(&snap).unwrap();
        hits.set(0);
        if with_events {
            let sch = schedule(m, &[(0, "source_plug_dp1"), (2000, "key_press_menu"), (2300, "key_release_all")]);
            m.attach_events(&sch).unwrap();
        } else {
            m.detach_events();
            m.attach_signal(&emu_devices::inputsignal::displayport_4k60());
        }
        let mut s = Session::attach(m, true).unwrap();
        s.run(m, 5300).unwrap();
        hits.get()
    };
    assert_eq!(run(&mut m, false), 0, "no press, no key code map");
    assert!(run(&mut m, true) > 0, "the press event reaches the key code map through pm_read");
}
