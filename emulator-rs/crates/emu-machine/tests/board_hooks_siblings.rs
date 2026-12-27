//! The `hooks` data of the KTC M27P20 and Cooler Master GP27U profiles point where they should.
//!
//! Default tier: profile values against the Dell reference constants and the per-firmware DDC maps (no firmware needed).
//! Ignored tier (long boots, firmware library, git-ignored; each test skips with a message when an image is absent):
//! the booted machine reaches `hooks.main_loop`, a `Session` runs from it, the standby and `pm_read` hooks fire at their
//! addresses, and the application's own key poll calls `pm_read` with the key address. Emulator only.
//! Tags: [C] run in these tests, [I] inferred.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;

struct Family {
    id: &'static str,
    dir: &'static str,
    fragment: &'static str,
    main_loop: u32,
    standby: u32,
    pm_read: u32,
}

const KTC: Family = Family {
    id: "ktc-m27p20p",
    dir: "ktc-m27p20p",
    fragment: "ktc-m27p20p",
    main_loop: 0x20_C037,
    standby: 0x20_D3EC,
    pm_read: 0x20_D303,
};
const GP27U: Family = Family {
    id: "cooler-master-gp27u",
    dir: "cooler-master-gp27u",
    fragment: "gp27u_1.45",
    main_loop: 0x20_B3C2,
    standby: 0x20_C7CF,
    pm_read: 0x20_C6E6,
};
const KEY_XDATA: u32 = 0x5F80;

fn image(f: &Family) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{}", f.dir))?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(f.fragment) && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no image {}/{}", f.dir, f.fragment);
    None
}

/// A machine booted to the first main-loop call of the profile.
fn booted(f: &Family) -> Option<Machine> {
    let m = cache::booted(&image(f)?, f.id, &BootTarget::MAIN_LOOP).unwrap();
    assert_eq!(m.cpu.pc, f.main_loop);
    Some(m)
}

fn check_profile(f: &Family) {
    let h = embedded(f.id).unwrap().hooks;
    assert_eq!(
        (h.main_loop, h.standby, h.pm_read, h.pm_key_xdata),
        (Some(f.main_loop), Some(f.standby), Some(f.pm_read), Some(KEY_XDATA)),
        "{}",
        f.id
    );
    // No counterpart on these firmwares (report: flash_read, module_load): nothing is installed, nothing is guessed.
    assert_eq!((h.flash_read, h.module_load), (None, None), "{}", f.id);
    // None of the values is a Dell address inherited by mistake.
    for (got, dell) in [(h.main_loop, MAIN_LOOP), (h.standby, STANDBY), (h.pm_read, PM_READ)] {
        assert_ne!(got, Some(dell), "{}", f.id);
    }
}

#[test]
fn ktc_profile_has_its_own_hook_addresses() {
    check_profile(&KTC);
}

#[test]
fn gp27u_profile_has_its_own_hook_addresses() {
    check_profile(&GP27U);
}

#[test]
fn main_loop_is_the_ddc_poll_of_the_firmware_map() {
    // As on the Dell (0x264bc1 is also its map's `main_loop`): the pass top is the DDC poll function.
    for f in [&KTC, &GP27U] {
        let path = repo_file(&format!("emulator-rs/data/ddc/{}.json", f.id)).unwrap();
        let map = DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap();
        assert_eq!(map.main_loop, f.main_loop, "{}", f.id);
    }
    assert_eq!(DdcMap::default().main_loop, MAIN_LOOP);
}

#[test]
fn dell_hooks_are_unchanged() {
    let h = embedded(DELL_ID).unwrap().hooks;
    assert_eq!(
        (h.main_loop, h.standby, h.pm_read, h.pm_key_xdata, h.module_load, h.flash_read),
        (Some(MAIN_LOOP), Some(STANDBY), Some(PM_READ), Some(KEY_XDATA), Some(MODULE_LOAD), Some(FLASH_READ))
    );
}

fn boots_and_session_runs(f: &Family) {
    let Some(mut m) = booted(f) else { return };
    let mut s = Session::attach(&mut m, true).unwrap();
    assert!(m.has_hook(f.standby) && m.has_hook(f.pm_read), "{}: the session installed both hooks", f.id);
    assert_eq!(s.run(&mut m, 300).unwrap(), RunEnd::Time, "{}", f.id);
    assert!(s.elapsed(&mut m).unwrap() >= 300, "{}: virtual time follows the profile's tick word", f.id);
    assert_eq!(m.cpu.pc, f.main_loop, "{}: every pass ends at the profile's main loop", f.id);
    s.close(&mut m);
    assert!(!m.has_hook(f.standby) && !m.has_hook(f.pm_read), "{}", f.id);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn ktc_boot_reaches_main_loop_and_session_runs() {
    boots_and_session_runs(&KTC);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn gp27u_boot_reaches_main_loop_and_session_runs() {
    boots_and_session_runs(&GP27U);
}

fn standby_and_key_hooks_fire(f: &Family) {
    let Some(mut m) = booted(f) else { return };
    let snapshot = m.snapshot();
    // Standby: unsuppressed, the arrival stops the run at the routine; suppressed, the routine returns to its caller.
    let s = Session::attach(&mut m, false).unwrap();
    assert_eq!(m.call(f.standby, &[], &[], 1_000_000).unwrap(), f.standby);
    assert_eq!(s.standby_calls().len(), 1, "{}", f.id);
    s.close(&mut m);
    m.restore(&snapshot).unwrap();
    let s = Session::attach(&mut m, true).unwrap();
    assert_eq!(m.call(f.standby, &[], &[], 1_000_000).unwrap(), Machine::CALL_RETURN, "{}", f.id);
    assert_eq!(s.standby_calls().len(), 1, "{}", f.id);
    // Key read: the hook answers the key byte for the profile's XDATA address, as the Dell hook does.
    s.set_key(0x42);
    assert_eq!(m.call(f.pm_read, &[KEY_XDATA], &[], 1_000_000).unwrap(), Machine::CALL_RETURN);
    assert_eq!(m.cpu.r[3], 0x42, "{}: the result is in r3", f.id);
    s.close(&mut m);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn ktc_standby_and_key_hooks_fire_at_the_profile_addresses() {
    standby_and_key_hooks_fire(&KTC);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn gp27u_standby_and_key_hooks_fire_at_the_profile_addresses() {
    standby_and_key_hooks_fire(&GP27U);
}

/// The application's own key poll (not the test) calls `pm_read` with the key address: from the main loop, the first
/// arrival at `pm_read` has r3 = 0x5f80 within a bounded number of instructions [C].
fn application_polls_the_key_byte(f: &Family) {
    let Some(mut m) = booted(f) else { return };
    let pc = m.run_until(&[f.pm_read], 50_000_000).unwrap();
    assert_eq!((pc, m.cpu.r[3]), (f.pm_read, KEY_XDATA), "{}", f.id);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn ktc_application_polls_the_key_byte_through_pm_read() {
    application_polls_the_key_byte(&KTC);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn gp27u_application_polls_the_key_byte_through_pm_read() {
    application_polls_the_key_byte(&GP27U);
}

/// The DDC host starts from the profile's main loop and gets a reply (Get VCP 0x10), through the firmware's map.
fn ddc_host_starts_from_the_profile(f: &Family) {
    let Some(mut m) = booted(f) else { return };
    let path = repo_file(&format!("emulator-rs/data/ddc/{}.json", f.id)).unwrap();
    let map = DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap();
    assert_eq!(Some(map.main_loop), m.board().hooks.main_loop);
    let r = DdcHost::with_map(&mut m, &[], map).send(&[1, 0x10], 0, 2).unwrap();
    assert_eq!((r.ended.as_str(), &r.data()[..3]), ("replied", &[0x02, 0x00, 0x10][..]), "{}", f.id);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn ktc_ddc_host_starts_from_the_profile_main_loop() {
    ddc_host_starts_from_the_profile(&KTC);
}

#[test]
#[ignore = "boot of 80M instructions"]
fn gp27u_ddc_host_starts_from_the_profile_main_loop() {
    ddc_host_starts_from_the_profile(&GP27U);
}
