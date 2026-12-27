//! The Dell UP2718Q with its 8051 standby processor: cold start, standby, off and wake, each handed from one
//! processor to the other by the two programs themselves. The dump is read without the closed PM range and Secure R2.
//! Skipped without the dump. Emulator only: nothing here is a measurement of the monitor.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing, clippy::panic)]

use emu_machine::{ApState, Button, DellPmConfig, DellSystem, read_holed};
use emu_testkit::{repo_file, skip_unless};

/// The application's last raw key byte.
const KEY_RAW: u32 = 0x46_E0C9;
/// The application's copy of the wake cause.
const CAUSE: u32 = 0x46_A46C;
/// The settings flag word in the EEPROM: bit 0 "was on", bit 1 factory mode, bit 2 burn-in latch.
const FLAGS: usize = 0xC3B;
/// Steps (about 1 ms of firmware time each) within which a start reaches the main loop.
const BOOT: u64 = 250_000;

fn flash() -> Option<Vec<u8>> {
    repo_file("firmware-library/UP2718Q-full-1.bin").map(|p| read_holed(&p).unwrap())
}

fn flags(s: &DellSystem) -> u8 {
    s.machine.eeprom_data().unwrap()[FLAGS]
}

fn byte(s: &DellSystem, at: u32) -> u8 {
    s.machine.read_memory(at, 1).unwrap()[0]
}

fn healthy(s: &DellSystem) {
    assert_eq!(s.pm().error(), None);
    assert!(!matches!(s.ap, ApState::Stopped(_)), "{:?}", s.ap);
}

/// Mains on with a source on `DisplayPort`, to the main loop.
fn on(flash: Vec<u8>, eeprom: Option<&[u8]>, config: DellPmConfig) -> DellSystem {
    let mut s = DellSystem::power_on(flash, eeprom, config, false).unwrap();
    s.source(true).unwrap();
    assert!(s.run_to(BOOT, DellSystem::at_main_loop).unwrap(), "main loop: {:?}", s.ap);
    // The power key is not taken while the application is still starting its picture.
    s.run(35_000).unwrap();
    healthy(&s);
    s
}

fn tap(s: &mut DellSystem, button: Button) {
    s.press(button);
    s.run(600).unwrap();
    s.release();
    s.run(600).unwrap();
}

/// Removes the source and waits for the application to be held in standby.
fn sleep(s: &mut DellSystem) {
    s.source(false).unwrap();
    assert!(s.run_to(100_000, |s| s.ap == ApState::Held).unwrap(), "no standby: {:?}", s.ap);
    s.run(3_000).unwrap();
    healthy(s);
}

/// Waits for application start number `boots` to reach the main loop.
fn woke(s: &mut DellSystem, boots: u32, cause: u8) {
    assert!(s.run_to(BOOT, |s| s.boots == boots && s.at_main_loop()).unwrap(), "no wake: {:?} {}", s.ap, s.boots);
    s.run(3_000).unwrap();
    healthy(s);
    assert_eq!((s.ap.clone(), byte(s, CAUSE)), (ApState::Running, cause));
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn a_cold_start_starts_the_8051_and_its_buttons_reach_the_application() {
    let mut s = on(skip_unless!(flash()), None, DellPmConfig::default());
    assert_eq!((s.boots, s.pm().resets(), s.pm().holds_application()), (1, 1, false));
    assert_eq!(s.pm().get(0x5536), 3, "the 8051 is in its running state");
    for (button, key) in
        [(Button::One, 0x20), (Button::Two, 0x04), (Button::Three, 0x08), (Button::Menu, 0x10), (Button::Exit, 0x02)]
    {
        s.press(button);
        assert!(s.run_to(3_000, |s| byte(s, KEY_RAW) == key).unwrap(), "{button:?}");
        s.release();
        assert!(s.run_to(3_000, |s| byte(s, KEY_RAW) == 0).unwrap(), "{button:?} release");
        s.run(2_000).unwrap();
    }
    healthy(&s);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn standby_without_a_source_and_a_wake_by_a_button() {
    let mut s = on(skip_unless!(flash()), None, DellPmConfig::default());
    sleep(&mut s);
    assert_eq!((s.pm().get(0x5535), s.pm().get(0x5536), flags(&s) & 1), (1, 2, 1), "standby mode, still 'on'");
    s.press(Button::Menu);
    s.run(600).unwrap();
    s.release();
    s.source(true).unwrap();
    woke(&mut s, 2, 3);
    assert_eq!((s.pm().resets(), s.pm().releases()), (1, 1));
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn the_power_key_turns_the_monitor_off_and_on_again() {
    let mut s = on(skip_unless!(flash()), None, DellPmConfig::default());
    tap(&mut s, Button::Power);
    assert!(s.run_to(20_000, |s| s.ap == ApState::Held).unwrap(), "{:?}", s.ap);
    s.run(3_000).unwrap();
    assert_eq!((s.pm().get(0x5535), flags(&s) & 1), (2, 0), "off mode, the 'was on' bit cleared");
    tap(&mut s, Button::Power);
    woke(&mut s, 2, 0x0C);
    assert_eq!(flags(&s) & 1, 1);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn the_power_key_in_standby_turns_off_and_a_second_press_wakes() {
    let mut s = on(skip_unless!(flash()), None, DellPmConfig::default());
    sleep(&mut s);
    tap(&mut s, Button::Power);
    assert_eq!((s.ap.clone(), s.pm().get(0x5535), flags(&s) & 1, s.boots), (ApState::Held, 2, 0, 1));
    let written: Vec<_> = s.pm().eeprom_calls().iter().map(|c| (c.address, c.first)).collect();
    assert_eq!(written, [(0xC3B, 0x21), (0xC3B, 0x20)], "the 8051 itself clears the bit");
    s.source(true).unwrap();
    tap(&mut s, Button::Power);
    woke(&mut s, 2, 0x0C);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn mains_off_and_on_keeps_the_monitor_off_or_on() {
    let flash = skip_unless!(flash());
    for turned_off in [true, false] {
        let mut s = on(flash.clone(), None, DellPmConfig::default());
        if turned_off {
            tap(&mut s, Button::Power);
            assert!(s.run_to(20_000, |s| s.ap == ApState::Held).unwrap());
            s.run(3_000).unwrap();
        }
        let eeprom = s.machine.eeprom_data().unwrap();
        let mut again = DellSystem::power_on(flash.clone(), Some(&eeprom), DellPmConfig::default(), false).unwrap();
        again.source(true).unwrap();
        assert!(again.run_to(BOOT, DellSystem::at_main_loop).unwrap());
        again.run(20_000).unwrap();
        healthy(&again);
        let want = if turned_off { ApState::Held } else { ApState::Running };
        assert_eq!(again.ap, want, "turned off before the mains cut: {turned_off}");
    }
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn buttons_one_and_two_with_power_from_off_enter_factory_mode() {
    let mut s = on(skip_unless!(flash()), None, DellPmConfig::default());
    tap(&mut s, Button::Power);
    assert!(s.run_to(20_000, |s| s.ap == ApState::Held).unwrap());
    s.run(3_000).unwrap();
    assert_eq!(flags(&s) & 0b110, 0);
    for button in [Button::One, Button::Two, Button::Power] {
        s.press(button);
    }
    s.run(1_500).unwrap();
    s.release();
    woke(&mut s, 2, 0x0E);
    s.run(30_000).unwrap();
    assert_eq!(flags(&s) & 0b110, 0b110);
}

#[test]
#[ignore = "boots the Dell dump with both processors; needs the local dump"]
fn if_the_8051_were_reset_at_standby_entry_it_would_write_eeprom_byte_0() {
    let config = DellPmConfig { status_alive: false, ..DellPmConfig::default() };
    let mut s = on(skip_unless!(flash()), None, config);
    sleep(&mut s);
    assert_eq!(s.pm().resets(), 2);
    tap(&mut s, Button::Power);
    let written: Vec<_> = s.pm().eeprom_calls().iter().map(|c| c.address).collect();
    assert_eq!(written, [0, 0], "the settings address the application posted is gone");
    assert_eq!(flags(&s) & 1, 1, "so the 'was on' bit stays set");
    s.source(true).unwrap();
    tap(&mut s, Button::Power);
    woke(&mut s, 2, 0x0C);
}
