//! The standby CPU's side of the button entry into factory mode (Dell UP2718Q). The standby program is entered at
//! its standby wait, its state byte 0x5535 is set to the off-by-button value 2, the buttons are held and the wake cause it
//! leaves for the application is read. Skipped without the flash dump. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used)]

use emu_i8051::pm::{BOOT, MAIN_WOKEN, POWER_GPIO, Pm, STANDBY_WAIT};
use emu_testkit::{repo_file, skip_unless};

/// The standby program's state byte.
const STATE: u16 = 0x5535;
/// Power only, and power with button 1: bit 2 of 0x0442 low, and bit 3 too.
const POWER: u8 = 0xFB;
const POWER_AND_1: u8 = 0xF3;

fn flash() -> Option<Vec<u8>> {
    emu_core::dump::read_holed(&repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()
}

/// The wake cause after holding these; `button2` pulls ADC channel 1 to 0.
fn wake(flash: &[u8], state: u8, gpio: u8, button2: bool) -> u8 {
    let mut pm = Pm::new(flash).unwrap();
    pm.boot(BOOT).unwrap();
    pm.core.pc = STANDBY_WAIT;
    pm.core.run(10_000_000).unwrap();
    pm.poke(STATE, state).unwrap();
    if button2 {
        pm.press("ladder 1").unwrap();
    }
    pm.poke(POWER_GPIO, gpio).unwrap();
    pm.watch("wake", 30_000_000, None, &[MAIN_WOKEN]).unwrap().wake_cause
}

#[test]
fn only_buttons_1_and_2_with_power_from_off_give_the_factory_wake_cause() {
    let flash = skip_unless!(flash());
    assert_eq!(wake(&flash, 2, POWER_AND_1, true), 0x0E, "1+2+power from off");
    assert_eq!(wake(&flash, 2, POWER, false), 0x0C, "power from off");
    assert_eq!(wake(&flash, 2, POWER_AND_1, false), 0x0C, "1+power from off");
    assert_eq!(wake(&flash, 2, POWER, true), 0x0C, "2+power from off");
    assert_eq!(wake(&flash, 0, POWER_AND_1, true), 0x03, "1+2+power from sleep, not off");
}

/// The wake cause when the power button goes down first and buttons 1 and 2 follow `lag` instructions later.
fn wake_late(flash: &[u8], lag: u64) -> u8 {
    let mut pm = Pm::new(flash).unwrap();
    pm.boot(BOOT).unwrap();
    pm.core.pc = STANDBY_WAIT;
    pm.core.run(10_000_000).unwrap();
    pm.poke(STATE, 2).unwrap();
    pm.poke(POWER_GPIO, POWER).unwrap();
    pm.core.run(lag).unwrap();
    pm.press("ladder 1").unwrap();
    pm.poke(POWER_GPIO, POWER_AND_1).unwrap();
    pm.watch("wake", 30_000_000, None, &[MAIN_WOKEN]).unwrap().wake_cause
}

/// there is no hold time in this path, only an order. The buttons are sampled once, when the power press is seen.
#[test]
fn buttons_pressed_after_power_has_been_seen_do_not_count() {
    let flash = skip_unless!(flash());
    for lag in [1_000_000, 5_000_000] {
        assert_eq!(wake_late(&flash, lag), 0x0C, "buttons {lag} instructions after the power press");
    }
}
