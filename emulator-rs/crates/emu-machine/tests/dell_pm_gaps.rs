//! The Dell's 8051 in standby and off: wake by a source on each input, DDC/CI, and the output pins. Emulator only:
//! nothing here is a measurement of the monitor. Skipped without the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing, clippy::panic)]

use emu_machine::{ApState, Button, DellPmConfig, DellSystem, Input, Link, read_holed};
use emu_testkit::{repo_file, skip_unless};

/// The application's copy of the wake cause (low byte) and second byte.
const CAUSE: u32 = 0x46_A46C;
/// The application's current input, by the index of [`Input`] (settings `0x4EDC60`, offset `0xC58`).
const CURRENT_INPUT: u32 = 0x4E_E8B8;
const BOOT: u64 = 250_000;

fn flash() -> Option<Vec<u8>> {
    repo_file("firmware-library/UP2718Q-full-1.bin").map(|p| read_holed(&p).unwrap())
}

fn byte(s: &DellSystem, at: u32) -> u8 {
    s.machine.read_memory(at, 1).unwrap()[0]
}

/// On with a picture on Mini `DisplayPort`, then the source gone and the monitor in standby.
fn standby(flash: Vec<u8>) -> DellSystem {
    let mut s = DellSystem::power_on(flash, None, DellPmConfig::default(), false).unwrap();
    s.source(true).unwrap();
    assert!(s.run_to(BOOT, DellSystem::at_main_loop).unwrap());
    s.run(35_000).unwrap();
    s.source(false).unwrap();
    assert!(s.run_to(100_000, |s| s.ap == ApState::Held).unwrap(), "no standby: {:?}", s.ap);
    s.run(3_000).unwrap();
    assert_eq!(s.boots, 1);
    s
}

fn off(flash: Vec<u8>) -> DellSystem {
    let mut s = standby(flash);
    s.press(Button::Power);
    s.run(600).unwrap();
    s.release();
    s.run(3_000).unwrap();
    assert_eq!(s.pm().get(0x5535), 2);
    s
}

/// The application's start number 2 has read the wake cause. It is returned before the application, which may find
/// no signal of its own, starts to scan the inputs.
fn woke(s: &mut DellSystem) -> (u8, u8) {
    let read = |s: &DellSystem| s.boots == 2 && s.at_main_loop() && byte(s, CAUSE) != 0;
    assert!(s.run_to(BOOT, read).unwrap(), "no wake: {:?}", s.ap);
    s.run(300).unwrap();
    assert_eq!(s.pm().error(), None);
    (byte(s, CAUSE), byte(s, CAUSE + 2))
}

fn stays_asleep(s: &mut DellSystem) {
    stays_asleep_after(s, 1);
}

fn stays_asleep_after(s: &mut DellSystem, boots: u32) {
    s.run(30_000).unwrap();
    assert_eq!(s.pm().error(), None);
    assert_eq!((s.ap.clone(), s.boots), (ApState::Held, boots));
}

fn video_wakes(input: Input, cause: u8) {
    let Some(flash) = flash() else { return };
    let mut s = standby(flash);
    s.connect(input, Link::Video).unwrap();
    assert_eq!(woke(&mut s), (cause, input as u8), "{input:?}");
    assert_eq!(byte(&s, CURRENT_INPUT), input as u8, "the application selects it");
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_source_on_displayport_wakes() {
    video_wakes(Input::DisplayPort, 0x0A);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_source_on_mini_displayport_wakes_and_is_selected() {
    video_wakes(Input::MiniDisplayPort, 0x0A);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_source_on_hdmi_1_wakes_and_is_selected() {
    video_wakes(Input::Hdmi1, 2);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_source_on_hdmi_2_wakes_and_is_selected() {
    video_wakes(Input::Hdmi2, 2);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn an_hdmi_cable_without_video_sleeps_on_and_video_later_wakes() {
    let mut s = standby(skip_unless!(flash()));
    s.connect(Input::Hdmi1, Link::Cable).unwrap();
    stays_asleep(&mut s);
    s.connect(Input::Hdmi1, Link::Unplugged).unwrap();
    stays_asleep(&mut s);
    s.connect(Input::Hdmi1, Link::Cable).unwrap();
    s.run(5_000).unwrap();
    s.connect(Input::Hdmi1, Link::Video).unwrap();
    assert_eq!(woke(&mut s), (2, 2));
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_displayport_cable_without_video_and_an_unplug_do_not_wake() {
    let mut s = standby(skip_unless!(flash()));
    for link in [Link::Cable, Link::Unplugged] {
        s.connect(Input::MiniDisplayPort, link).unwrap();
        s.connect(Input::DisplayPort, link.min(Link::Cable)).unwrap();
        stays_asleep(&mut s);
    }
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_displayport_source_does_not_wake_a_monitor_that_was_switched_off() {
    let flash = skip_unless!(flash());
    for input in [Input::DisplayPort, Input::MiniDisplayPort] {
        let mut s = off(flash.clone());
        s.connect(input, Link::Video).unwrap();
        stays_asleep(&mut s);
    }
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn an_hdmi_source_restarts_a_switched_off_monitor_which_switches_off_again() {
    let flash = skip_unless!(flash());
    for input in [Input::Hdmi1, Input::Hdmi2] {
        let mut s = off(flash.clone());
        s.connect(input, Link::Video).unwrap();
        assert!(s.run_to(BOOT, |s| s.boots == 2).unwrap(), "{input:?}");
        assert!(s.run_to(BOOT, |s| s.ap == ApState::Held).unwrap(), "{input:?}");
        s.run(3_000).unwrap();
        assert!(!s.outputs().led_on, "{input:?}");
        stays_asleep_after(&mut s, 2);
    }
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn ddc_in_standby_is_answered_with_a_null_message_and_some_requests_wake() {
    let flash = skip_unless!(flash());
    let messages: [(&[u8], Option<u8>); 7] = [
        (&[0x03, 0xD6, 0, 1], Some(7)),
        (&[0x01, 0x10], Some(0x11)),
        (&[0xF3, 0, 0], Some(0x11)),
        (&[0x03, 0xD6, 0, 4], None),
        (&[0x03, 0xD6, 0, 5], None),
        (&[0x03, 0x10, 0, 0x20], None),
        (&[0x03, 0x60, 0, 0x12], None),
    ];
    for (message, cause) in messages {
        let mut s = standby(flash.clone());
        assert!(s.standby_ddc(message));
        assert!(s.run_to(2_000, |s| s.standby_ddc_reply().is_some()).unwrap(), "{message:02x?}");
        assert_eq!(s.standby_ddc_reply().unwrap(), [0x6E, 0x80, 0xBE], "{message:02x?}");
        match cause {
            Some(cause) => assert_eq!(woke(&mut s).0, cause, "{message:02x?}"),
            None => stays_asleep(&mut s),
        }
    }
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn the_led_and_rail_pins_follow_standby_off_and_wake() {
    let mut s = DellSystem::power_on(skip_unless!(flash()), None, DellPmConfig::default(), false).unwrap();
    s.source(true).unwrap();
    assert!(s.run_to(BOOT, DellSystem::at_main_loop).unwrap());
    s.run(35_000).unwrap();
    let on = s.outputs();
    assert_eq!((on.led_on, on.rail_434_7, on.panel_supply), (true, Some(true), Some(true)), "{on:?}");
    s.source(false).unwrap();
    assert!(s.run_to(100_000, |s| s.ap == ApState::Held).unwrap());
    let mut duties = std::collections::BTreeSet::new();
    for _ in 0..40 {
        s.run(100).unwrap();
        duties.insert(s.outputs().led_duty);
    }
    let asleep = s.outputs();
    assert_eq!((asleep.led_on, asleep.rail_434_7, asleep.panel_supply), (true, Some(false), Some(false)), "{asleep:?}");
    assert!(duties.len() > 10, "the LED duty ramps: {duties:?}");
    s.press(Button::Power);
    s.run(600).unwrap();
    s.release();
    s.run(3_000).unwrap();
    assert!(!s.outputs().led_on, "off: LED dark");
    s.press(Button::Power);
    s.run(600).unwrap();
    s.release();
    s.source(true).unwrap();
    woke(&mut s);
    s.run(35_000).unwrap();
    let back = s.outputs();
    assert_eq!((back.led_on, back.rail_434_7, back.panel_supply), (true, Some(true), Some(true)), "{back:?}");
}
