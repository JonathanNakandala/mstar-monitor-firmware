//! The `hooks` data of the LG 28MQ780 profile and why the application does not come back to its DDC poll.
//!
//! Default tier: profile values against the Dell reference constants, the Samsung profile that extends this one, and the
//! DDC map (no firmware needed). Ignored tier (a boot of about 105M instructions; each test skips with a message when
//! the image is absent): the boot reaches `hooks.main_loop`, a `Session` runs, the DDC poll is not reached while the gate
//! byte is 0, and (a hypothesis test, not a model) the poll runs and takes a DDC message once the byte is nonzero.
//! Tags: [C] run in these tests, [I] inferred. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::HookAction;
use emu_machine::cache::{self, BootTarget};
use emu_machine::*;
use emu_testkit::repo_file;
use std::cell::Cell;
use std::rc::Rc;

const ID: &str = "lg-28mq780";
/// Once per iteration of the application main function 0x25edce (its two call sites 0x25ee3a and 0x25ee61).
const MAIN_LOOP: u32 = 0x25_EB8E;
/// The DDC poll (8 receiver slots); its only caller is 0x25ee6c, taken only while `GATE` is nonzero.
const POLL: u32 = 0x20_BDCD;
/// The byte the main function tests before calling the poll (0x540000 - 0x7073).
const GATE: u32 = 0x53_8F8D;

fn image() -> Option<Vec<u8>> {
    let root = repo_file("firmware-library/mstar/mst9u4/lg-28mq780")?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains("3.03_update-image") && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no LG 28MQ780 3.03 update image");
    None
}

/// A machine booted to the first main-loop call of the profile.
fn booted() -> Option<Machine> {
    let m = cache::booted(&image()?, ID, &BootTarget::MAIN_LOOP).unwrap();
    assert_eq!(m.cpu.pc, MAIN_LOOP);
    Some(m)
}

fn counter(m: &mut Machine, at: u32) -> Rc<Cell<u64>> {
    let n = Rc::new(Cell::new(0));
    let c = Rc::clone(&n);
    m.cpu.add_hook(
        at,
        Box::new(move |_, _| {
            c.set(c.get() + 1);
            Ok(HookAction::Run)
        }),
    );
    n
}

#[test]
fn lg28_profile_has_its_own_main_loop() {
    let h = embedded(ID).unwrap().hooks;
    assert_eq!(h.main_loop, Some(MAIN_LOOP));
    // Unknown stays unset (report: standby and pm_read candidates not set because Samsung inherits them; no key poll
    // found, so no pm_key_xdata; no flash-read or module counterpart): nothing is guessed.
    assert_eq!((h.standby, h.pm_read, h.pm_key_xdata, h.flash_read, h.module_load), (None, None, None, None, None));
    assert_ne!(h.main_loop, Some(MAIN_LOOP_DELL));
}

const MAIN_LOOP_DELL: u32 = emu_machine::MAIN_LOOP;

#[test]
fn main_loop_is_not_the_ddc_poll_of_the_firmware_map() {
    // Unlike KTC and GP27U (where the pass top is the DDC poll) the poll of this firmware is behind a gate byte.
    let path = repo_file("emulator-rs/data/ddc/lg-28mq780.json").unwrap();
    let map = DdcMap::from_json(&std::fs::read_to_string(path).unwrap()).unwrap();
    assert_eq!(map.main_loop, POLL);
    assert_ne!(Some(map.main_loop), embedded(ID).unwrap().hooks.main_loop);
    assert!(map.server.is_some(), "the map still calls the per-message server directly");
}

#[test]
fn samsung_does_not_inherit_the_lg28_main_loop() {
    // Samsung extends this profile and sets main_loop itself (0x2101a3, its own); the LG address must not leak into it.
    let h = embedded("samsung-odyssey-g5").unwrap().hooks;
    assert_eq!((h.main_loop, h.standby, h.pm_read), (Some(0x21_01a3), None, None));
    assert_ne!(h.main_loop, Some(MAIN_LOOP));
}

#[test]
fn dell_hooks_are_unchanged() {
    let h = embedded(DELL_ID).unwrap().hooks;
    assert_eq!(
        (h.main_loop, h.standby, h.pm_read, h.pm_key_xdata, h.module_load, h.flash_read),
        (
            Some(emu_machine::MAIN_LOOP),
            Some(STANDBY),
            Some(PM_READ),
            Some(KEY_XDATA),
            Some(MODULE_LOAD),
            Some(FLASH_READ)
        )
    );
}

#[test]
#[ignore = "boot of 105M instructions"]
fn boot_reaches_main_loop_and_session_runs() {
    let Some(mut m) = booted() else { return };
    let mut s = Session::attach(&mut m, true).unwrap();
    assert_eq!(s.run(&mut m, 300).unwrap(), RunEnd::Time);
    assert!(s.elapsed(&mut m).unwrap() >= 300, "virtual time follows the profile's tick word");
    assert_eq!(m.cpu.pc, MAIN_LOOP, "every pass ends at the profile's main loop");
    assert!(s.passes >= 1);
    s.close(&mut m);
}

/// [C] The poll is not reached by the application on its own: the gate byte stays 0 and the poll never runs, while the
/// main loop keeps coming round (the idle task loop is alive; this is not a hang).
#[test]
#[ignore = "boot of 105M instructions"]
fn poll_is_not_reached_while_the_gate_byte_is_zero() {
    let Some(mut m) = booted() else { return };
    let polls = counter(&mut m, POLL);
    let passes = counter(&mut m, 0x25_EE45); // top of the idle task loop (taken only while the gate is 0)
    m.step(150_000_000).unwrap();
    assert_eq!(m.read_memory(GATE, 1).unwrap()[0], 0, "nothing writes the gate byte");
    assert_eq!(polls.get(), 0, "the DDC poll is not called");
    assert!(passes.get() > 100, "the idle task loop keeps iterating: {}", passes.get());
}

/// [C] Hypothesis test (a poke, so not the model): with the gate byte nonzero the same code calls the poll on every
/// iteration, and the poll takes a message from the receiver slot and replies without the direct server call.
#[test]
#[ignore = "boot of 105M instructions"]
fn poll_runs_and_serves_a_message_once_the_gate_byte_is_set() {
    let Some(mut m) = booted() else { return };
    m.write_memory(GATE, &[1]).unwrap();
    let polls = counter(&mut m, POLL);
    m.step(2_000_000).unwrap();
    assert!(polls.get() > 1000, "poll calls in 2M instructions: {}", polls.get());
    // The receiver state array of the poll is 0x537570 (the profile's DDC map lists 0x537568, which the server-direct
    // route does not use): a map for the natural route.
    let map = DdcMap::from_json(
        r#"{"board":"lg-28mq780","status":"proposed","main_loop":"0x20bdcd","buffers":"0x55d734","buffer_size":"0x80",
            "lengths":"0x537b24","states":"0x537570","complete":5,"parser":"0x261b9b","checksummed":"0x20b9ad",
            "pass_limit":600000000}"#,
    )
    .unwrap();
    let r = DdcHost::with_map(&mut m, &[], map).send(&[1, 0x10], 0, 2).unwrap();
    assert_eq!(r.ended, "replied", "the poll consumed the message");
}
