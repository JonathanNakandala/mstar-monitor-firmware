//! Reference with Dimming on Auto asks every zone full, in whatever order the row was chosen, the HDR signal came and
//! stock's Smart HDR was set, and after a sleep. Looked at where the block takes stock's place in the backlight update,
//! and in the bytes for the LED drivers. Any build of the menu (`MENU_BUILD`). Set `MENU_IMAGES` to the folder holding
//! `fixes.bin`. Emulator only: the zone statistics are made up.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_sleep_support/mod.rs"]
mod safe_loader_sleep_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use std::cell::RefCell;
use std::rc::Rc;

use custom_menu_source::*;
use custom_menu_support::*;
use emu_aeon_exec::HookAction;
use emu_aeon_exec::spr::SR;
use emu_aeon_exec::tick::SR_TEE;
use emu_core::{Addr, Width};
use emu_testkit::skip_unless;
use safe_loader_sleep_support::{How, SETTINGS_PTR, UI, Wake, live, wake};

const SDR: &str = r#"{"timing":"cta:97"}"#;
/// EEPROM byte of stock's Smart HDR setting; bits 7 and 4: 0x00 Off, 0x80 Normal, 0x90 Vivid.
const SMART_HDR: usize = 0xC3C;
const CHOICES: [u8; 3] = [0x00, 0x80, 0x90];
const ZONE_COUNT: u32 = 384;
/// Stock's call "block statistics to zone targets" (r4: the targets), which the block takes over, and what follows it.
const ZONE_CALL: u32 = 0x2D_EA6A;
const ZONE_CALL_BACK: u32 = ZONE_CALL + 4;
const LED_UPDATE: u32 = 0x23_E096;
/// Stock's HDR processing is on.
const HDR_ON: u32 = 0x47_3650;
const STATISTICS: u32 = 0x8CFC_2000;

/// What the backlight does with a picture that is bright in one part and black in the rest, after 60 updates as the frame
/// clock makes them, interrupts off: the last zone targets and the bytes sent. The machine is put back.
fn backlight_now(k: &mut Keys) -> (Vec<u32>, Vec<u8>) {
    let saved = k.run.m.snapshot();
    let sr = k.run.m.cpu.sprs.get(SR);
    k.run.m.cpu.sprs.set(SR, sr & !SR_TEE);
    k.run.m.cpu.next_event = u64::MAX;
    let at = Rc::new(RefCell::new(0));
    let targets = Rc::new(RefCell::new(Vec::new()));
    let seen = Rc::clone(&at);
    k.run.m.cpu.add_hook(
        ZONE_CALL,
        Box::new(move |cpu, _| {
            *seen.borrow_mut() = cpu.r[4];
            Ok(HookAction::Run)
        }),
    );
    let out = Rc::clone(&targets);
    k.run.m.cpu.add_hook(
        ZONE_CALL_BACK,
        Box::new(move |_, memory| {
            let from = *at.borrow();
            *out.borrow_mut() =
                (0..ZONE_COUNT).map(|z| memory.load(Addr::new(from + 2 * z), Width::Half)).collect::<Result<_, _>>()?;
            Ok(HookAction::Run)
        }),
    );
    k.run.m.write_memory(UI, &[0x10]).unwrap(); // a picture, no menu
    k.run.m.write_memory(0x46_BA05, &[1]).unwrap();
    let picture: Vec<u8> = (0..16 * 64).map(|i| if (400..440).contains(&i) { 255 } else { 0 }).collect();
    for _ in 0..60 {
        k.run.m.write_memory(STATISTICS, &picture).unwrap();
        k.run.m.write_memory(0x46_BA06, &[1]).unwrap();
        k.run.m.call(LED_UPDATE, &[], &[], 5_000_000).unwrap();
    }
    for at in [ZONE_CALL, ZONE_CALL_BACK] {
        k.run.m.cpu.remove_hook(at);
    }
    let map = k.run.m.read_memory(0x3B_E6EE, 2 * ZONE_COUNT as usize).unwrap();
    let wire = map.as_chunks::<2>().0.iter().map(|e| u32::from(u16::from_le_bytes(*e)));
    let wire = wire.map(|e| k.byte(0x3B_E35A + ((e >> 8) * 16 + (e & 0xFF) - 17) * 2 + 3)).collect();
    k.run.m.restore(&saved).unwrap();
    (targets.take(), wire)
}

/// Whether every zone is asked full. Anything between that and stock's moving zones fails the test.
fn uniform(k: &mut Keys, what: &str) -> bool {
    let (targets, wire) = backlight_now(k);
    assert_eq!(targets.len(), ZONE_COUNT as usize, "{what}: the zone step did not run");
    let full = targets.iter().filter(|&&t| t == 0xFF00).count();
    let one_byte = wire.iter().all(|&b| b == wire[0]);
    let setting = k.byte(k.word_at(SETTINGS_PTR) + SMART_HDR as u32) & 0x90;
    eprintln!(
        "{what}: {full} zones full, LED bytes {}..{}, Smart HDR {setting:#04x}, HDR {}",
        wire.iter().min().unwrap(),
        wire.iter().max().unwrap(),
        k.byte(HDR_ON)
    );
    let all = full == ZONE_COUNT as usize;
    if k.byte(HDR_ON) == 1 {
        assert_eq!(all, one_byte, "{what}: targets and LED bytes disagree"); // in SDR stock drives every LED the same
    }
    assert!(all || full < 40, "{what}: {full} zones full");
    all
}

fn with_smart_hdr(setting: u8) -> Option<Monitor> {
    let mut monitor = good("fixes")?;
    let first = Keys::boot_to_menu(&monitor); // which fills an empty EEPROM
    monitor.power_off(&first.run);
    monitor.eeprom[SMART_HDR] = monitor.eeprom[SMART_HDR] & !0x90 | setting;
    Some(monitor)
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_signal_first_then_reference() {
    for setting in CHOICES {
        let mut k = custom_with(&skip_unless!(with_smart_hdr(setting)), HDR10, &[]);
        assert!(!uniform(&mut k, "before the choice"));
        hdr_to(&mut k, 2);
        k.go("wait 8000");
        assert_eq!(features(&k).backlight, [0; 3], "all Auto");
        assert!(uniform(&mut k, "signal, Reference"), "Smart HDR was {setting:#04x}");
        plug(&mut k, SDR, &[]);
        k.go("wait 20000");
        assert!(!uniform(&mut k, "then SDR"));
        plug(&mut k, HDR10, &[]);
        k.go("wait 20000");
        assert!(uniform(&mut k, "and HDR again"), "Smart HDR was {setting:#04x}");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn reference_first_then_the_signal() {
    for setting in CHOICES {
        let mut k = custom_with(&skip_unless!(with_smart_hdr(setting)), SDR, &[]);
        hdr_to(&mut k, 2);
        k.go("wait 8000");
        assert!(!uniform(&mut k, "Reference on SDR"));
        plug(&mut k, HDR10, &[]);
        k.go("wait 20000");
        assert!(uniform(&mut k, "Reference, signal"), "Smart HDR was {setting:#04x}");
    }
}

/// From zoned, Pleasing and Calibrated to Reference, and away from it.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn only_reference_is_uniform_on_auto() {
    let mut k = custom_with(&skip_unless!(good("fixes")), HDR10, &[]);
    for mode in [2, 3, 2, 4, 2, 1, 2, 0, 2] {
        if mode == 1 && live_menu() {
            continue; // not offered there
        }
        hdr_to(&mut k, mode);
        k.go("wait 8000");
        assert_eq!(uniform(&mut k, &format!("mode {mode}")), mode == 2, "mode {mode}");
    }
}

/// Nothing chosen is kept over a sleep: zones move again until Reference is chosen again.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn after_a_sleep_reference_has_to_be_chosen_again() {
    for how in [How::PowerKey, How::Unplug] {
        let mut monitor = skip_unless!(good("fixes"));
        let mut k = custom_with(&monitor, HDR10, &[]);
        hdr_to(&mut k, 2);
        k.go("wait 8000");
        assert!(uniform(&mut k, "before the sleep"));
        let mut run = k.run;
        assert!(live(&mut run, how, 2_000, 150_000).standby_at.is_some(), "{how:?}: no standby");
        monitor.power_off(&run);
        let mut k = Keys::drive(wake(&monitor, Wake::by(0xC)).0);
        plug(&mut k, HDR10, &[]);
        k.go("wait 95000");
        assert_eq!((k.run.manager_phase(), features(&k)), (ACTIVE, ALL_STOCK), "{how:?}");
        assert!(!uniform(&mut k, "awake"));
        k.tap("ok", 2);
        enter(&mut k);
        select(&mut k, MASTER);
        hdr_to(&mut k, 2);
        k.go("wait 8000");
        assert!(uniform(&mut k, "chosen again"), "{how:?}");
    }
}
