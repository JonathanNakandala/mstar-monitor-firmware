//! The two halves of the button entry into factory mode (Dell UP2718Q), joined by the bytes
//! the standby program really hands over. The 8051 runs from "off by the button" with buttons held, scans them, and its
//! power-up step posts the registers (RIU 0x103380 the wake cause, RIU 0x10181E the hand-over flag; XDATA 0x3380 and
//! 0x181E); those bytes are read back and the application is started on that cause. Still two machines, and the step into
//! "power up" is set by hand. Skipped without the flash dump. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use emu_i8051::pm::{BOOT, MAIN_WOKEN, POWER_GPIO, Pm, STANDBY_WAIT};
use emu_session::Server;
use emu_testkit::{repo_file, skip_unless};
use serde_json::{Value, json};

const STATE: u16 = 0x5535;
/// `power_state_machine`'s step (1: power up), the PM main loop and the return from `post_wake_cause` in that step.
const POWER_SUBSTATE: u16 = 0x5536;
const MAIN_LOOP: u16 = 0xAA2E;
const AFTER_POST: u16 = 0x4EAA;
/// XDATA view of RIU 0x103380 and 0x10181E.
const CAUSE_REG: u16 = 0x3380;
const HANDOVER_REG: u16 = 0x181E;
/// Address of the low byte of the settings flag word (0xC3B) in RAM.
const FLAGS: u32 = 5_171_355;
/// Factory mode (bit 1) and the burn-in latch (bit 2).
const FACTORY_BITS: u64 = 0b110;

/// Runs the standby program from off with power and, if asked, buttons 1 and 2 held. The two hand-over bytes.
fn hand_over(flash: &[u8], combo: bool) -> (u8, u8) {
    let mut pm = Pm::new(flash).unwrap();
    pm.boot(BOOT).unwrap();
    pm.core.pc = STANDBY_WAIT;
    pm.core.run(10_000_000).unwrap();
    pm.poke(STATE, 2).unwrap();
    if combo {
        pm.press("ladder 1").unwrap();
    }
    pm.poke(POWER_GPIO, if combo { 0xF3 } else { 0xFB }).unwrap();
    let seen = pm.watch("wake", 30_000_000, None, &[MAIN_WOKEN]).unwrap();
    // The harness enters at the standby wait, so the main loop's power-up step is selected by hand.
    pm.poke(POWER_SUBSTATE, 1).unwrap();
    pm.core.pc = MAIN_LOOP;
    pm.core.run_until(30_000_000, &[AFTER_POST]).unwrap();
    assert_eq!(pm.core.pc, AFTER_POST, "the power-up step posted a cause");
    assert_eq!(pm.peek(CAUSE_REG).unwrap(), seen.wake_cause, "the posted byte is the scan's wake cause");
    (pm.peek(CAUSE_REG).unwrap(), pm.peek(HANDOVER_REG).unwrap())
}

fn ask(server: &mut Server, request: &Value) -> Value {
    let answer: Value = serde_json::from_str(&server.handle(&request.to_string()).0).unwrap();
    assert_eq!(answer["ok"], true, "{answer}");
    answer["result"].clone()
}

/// The factory bits after a start on `cause`, from an EEPROM settled by one earlier power-button start.
fn factory_bits(image: &str, scratch: &std::path::Path, cause: u8) -> u64 {
    let mut server = Server::new(scratch, None).unwrap();
    let load = |extra: Value| {
        let mut r = json!({"op": "load", "image": image, "board": "dell-up2718q", "effects": {"devices": true}});
        r.as_object_mut().unwrap().extend(extra.as_object().unwrap().clone());
        r
    };
    for extra in [json!({}), json!({"keep_eeprom": true, "wake_cause": 12})] {
        ask(&mut server, &load(extra));
        ask(&mut server, &json!({"op": "run", "ticks": 30000}));
    }
    ask(&mut server, &load(json!({"keep_eeprom": true, "wake_cause": cause})));
    ask(&mut server, &json!({"op": "run", "ticks": 30000}));
    let got = ask(&mut server, &json!({"op": "mem", "address": FLAGS, "length": 1}));
    u64::from_str_radix(got["hex"].as_str().unwrap(), 16).unwrap() & FACTORY_BITS
}

#[test]
#[ignore = "runs the standby program and boots the Dell stock dump six times; needs the local dump"]
fn the_standby_programs_hand_over_enters_factory_mode_in_the_application() {
    let path = skip_unless!(repo_file("firmware-library/UP2718Q-full-1.bin"));
    let flash = emu_core::dump::read_holed(&path).unwrap();
    let image = path.to_str().unwrap();
    let scratch = std::env::temp_dir().join(format!("pm-factory-join-{}", std::process::id()));
    for (combo, want_cause, want_bits) in [(true, 14, FACTORY_BITS), (false, 12, 0)] {
        let (cause, flag) = hand_over(&flash, combo);
        assert_eq!((cause, flag), (want_cause, 2), "registers left by the standby program, combo {combo}");
        assert_eq!(factory_bits(image, &scratch, cause), want_bits, "application started on cause {cause}");
    }
}
