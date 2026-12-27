//! Every wake cause with the "was on" bit set and clear: each boot passes the CRC and the patcher, and no wake counts
//! as a try unless the module is reached. Also: loader state left in DRAM by the last session. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_sleep_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_sleep_support::*;
use safe_loader_support::*;

fn one(stock: &emu_machine::ScratchFlash, cause: Option<u8>, on: bool, how: How) {
    let mut mon = monitor(installed(stock, "safe_loader", "healthy"));
    // An EEPROM the application has initialised (a short session, before the load).
    let (mut first, _) = wake(&mon, Wake::cold());
    assert!(first.passes(30));
    mon.power_off(&first);
    if !on {
        mon.eeprom[C3B] &= !1;
    }
    let (mut run, boot) = wake(&mon, Wake { cause });
    assert!(boot.crc && boot.patcher, "cause {cause:?}");
    assert_eq!(boot.cause_read, cause.unwrap_or(0));
    if boot.off_in_boot {
        assert_eq!(record_of(&run), [0xFF; 6], "off before the load: no try used");
        println!(
            "cause={cause:x?} c3b0={} {how:?}: crc={} patcher={} read={:#x} STANDBY BEFORE THE MAIN LOOP req={} phase={} record={:02x?}",
            u8::from(on),
            boot.crc,
            boot.patcher,
            boot.cause_read,
            run.m.read_memory(POWER_REQ, 1).unwrap()[0],
            run.phase(),
            record_of(&run)
        );
        return;
    }
    let out = live(&mut run, how, 100_000, 100_000);
    if how == How::Cut && out.standby_at.is_none() {
        assert_eq!((out.phase, out.record[4]), (PHASE_RUN, 3), "cause {cause:?}");
    } else if out.phase != PHASE_RUN {
        assert_eq!(out.record, [0xFF; 6], "asleep before the load: no try used");
    }
    println!(
        "cause={cause:x?} c3b0={} {how:?}: crc={} patcher={} read={:#x} standby_at={:?} req={} phase={} calls={} record={:02x?} c3b={:#x}",
        u8::from(on),
        boot.crc,
        boot.patcher,
        boot.cause_read,
        out.standby_at,
        out.req,
        out.phase,
        out.calls,
        out.record,
        out.c3b
    );
}

fn causes(list: &[Option<u8>]) {
    let Some(stock) = stock() else { return };
    for &cause in list {
        for on in [true, false] {
            for how in [How::Cut, How::NoSource] {
                one(&stock, cause, on, how);
            }
        }
    }
}

#[test]
#[ignore = "many full boots; needs the dump"]
fn wake_a() {
    causes(&[None, Some(0), Some(3), Some(6)]);
}

#[test]
#[ignore = "many full boots; needs the dump"]
fn wake_b() {
    causes(&[Some(7), Some(0xA), Some(0xB), Some(0xC)]);
}

#[test]
#[ignore = "many full boots; needs the dump"]
fn wake_c() {
    causes(&[Some(0xE), Some(0xF), Some(0x10), Some(0x11)]);
}

#[test]
#[ignore = "many full boots; needs the dump"]
fn wake_d() {
    causes(&[Some(0x12), Some(1), Some(2), Some(5)]);
}

/// DRAM that keeps the last session's loader state (the standby CPU stays powered; the DRAM may or may not).
#[test]
#[ignore = "many full boots; needs the dump"]
fn retained_dram() {
    let stock = skip_unless!(stock());
    let mon = monitor(installed(&stock, "safe_loader", "healthy"));
    let (mut run, _) = wake(&mon, Wake::cold());
    assert!(run.load_time() && run.trial_end() && run.passes(30));
    let kept = run.m.read_memory(STATE, 0x1_0000).unwrap();
    for phase in [PHASE_WAIT, PHASE_OFF, PHASE_RUN, PHASE_IN_MODULE] {
        let mut old = kept.clone();
        old[4..8].copy_from_slice(&phase.to_le_bytes());
        let mut mon = monitor(installed(&stock, "safe_loader", "healthy"));
        mon.eeprom = run.m.eeprom_data().unwrap();
        // Written where the patcher starts, so everything it and the application do comes after.
        let mut r = mon.power_on_to(PATCHER, |_| {});
        r.m.write_memory(STATE, &old).unwrap();
        r.m.run_until(&[MAIN], 900_000_000).unwrap();
        let at_main = (r.phase(), r.calls());
        assert!(r.load_time() && r.trial_end() && r.passes(30) && r.answers_ddc());
        assert_eq!((at_main, r.phase(), record_of(&r)[4]), ((PHASE_WAIT, 0), PHASE_RUN, 3));
        println!(
            "stale phase {phase}: at main loop (phase, calls)={at_main:?}, later phase={} calls={} record={:02x?}",
            r.phase(),
            r.calls(),
            record_of(&r)
        );
    }
}
