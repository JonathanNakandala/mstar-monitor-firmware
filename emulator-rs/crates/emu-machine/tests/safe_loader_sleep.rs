//! Sleeping inside the module's trial (`firmware/loader/README.md`): the loader gives the attempt back. Faulty modules must still be given up. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_sleep_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_sleep_support::*;
use safe_loader_support::manager;
use safe_loader_support::*;

const LOADER: &str = "safe_loader";
const SLEEPS: [How; 4] = [How::PowerKey, How::Ddc(5, 0), How::Ddc(4, 0), How::Unplug];

/// One wake that is put to sleep 45 s in.
fn nap(mon: &mut Monitor, how: How) -> Ended {
    let (mut run, boot) = wake(mon, Wake::by(0xC));
    assert!(boot.crc && boot.patcher && !boot.off_in_boot);
    let out = live(&mut run, how, 45_000, 80_000);
    mon.power_off(&run);
    out
}

/// Attempts left after each of four naps.
fn naps(module_name: &str, how: How) -> Option<Vec<(u32, u8, bool)>> {
    let stock = stock()?;
    let mut mon = monitor(installed(&stock, LOADER, module_name));
    let out: Vec<_> = (0..4)
        .map(|_| {
            let e = nap(&mut mon, how);
            (e.phase, e.record[4], e.standby_at.is_some())
        })
        .collect();
    println!("naps {module_name} {how:?}: (phase, attempts left, reached standby) {out:?}");
    Some(out)
}

macro_rules! sleeps {
    ($($name:ident => $i:literal);*) => {$(
        #[test]
        #[ignore = "four full boots; needs the dump"]
        fn $name() {
            let out = skip_unless!(naps("healthy", SLEEPS[$i]));
            assert_eq!(out, [(3, 3, true); 4]);
        }
    )*};
}

sleeps!(
    refill_power_key => 0;
    refill_d6_off => 1;
    refill_d6_suspend => 2;
    refill_unplug => 3
);

#[test]
#[ignore = "four full boots; needs the dump"]
fn refill_does_not_forgive_a_module_that_never_reports_healthy() {
    let out = skip_unless!(naps("silent", How::PowerKey));
    assert_eq!(out.iter().map(|o| (o.0, o.1)).collect::<Vec<_>>(), [(3, 2), (3, 1), (3, 0), (2, 0)]);
}

#[test]
#[ignore = "four full boots; needs the dump"]
fn refill_does_not_forgive_a_dropped_module() {
    let out = skip_unless!(naps("state_wipe", How::PowerKey));
    assert_eq!(out.iter().map(|o| o.1).collect::<Vec<_>>(), [2, 1, 0, 0]);
}

#[test]
#[ignore = "full boots; needs the dump"]
fn pulled_mains_in_the_trial_still_counts() {
    let out = skip_unless!(naps("healthy", How::Cut));
    assert_eq!(out.iter().map(|o| (o.0, o.1)).collect::<Vec<_>>(), [(3, 2), (3, 1), (3, 0), (2, 0)]);
}

#[test]
#[ignore = "full boots; needs the dump"]
fn faulty_modules_are_still_given_up() {
    let stock = skip_unless!(stock());
    for name in ["crash", "hang", "bad_stack", "silent"] {
        let mut mon = monitor(installed(&stock, LOADER, name));
        let boots: Vec<Boot> = (0..5).map(|_| session(&mut mon)).collect();
        println!("faults {name}: {boots:?} record {:02x?}", mon.record());
        let bad = if name == "silent" { Boot::Active } else { Boot::Dead };
        assert_eq!(boots, [bad, bad, bad, Boot::Stock, Boot::Stock], "{name}");
    }
}

#[test]
#[ignore = "full boots; needs the dump"]
fn manager_with_code_gets_its_attempt_back_from_every_kind_of_sleep() {
    for how in SLEEPS {
        let out = skip_unless!(naps("manager", how));
        assert_eq!(out, [(3, 3, true); 4], "{how:?}");
    }
    let out = skip_unless!(naps("manager", How::Cut));
    assert_eq!(out.iter().map(|o| (o.0, o.1)).collect::<Vec<_>>(), [(3, 2), (3, 1), (3, 0), (2, 0)]);
}

/// The flash gate (which `flash_read` honours, and the manager waits for) held closed: the manager stays before its
/// code for as long as the test wants. A sleep then gives the attempt back for the first 30 s, later not, and the
/// loader's own refill never comes.
#[test]
#[ignore = "full boots; needs the dump"]
fn a_sleep_while_the_manager_is_still_loading_is_not_a_failed_start_at_first() {
    const GATE: u32 = 0x0047_24C6;
    let stock = skip_unless!(stock());
    for (sleep_at, left) in [(Some(5_000), 3), (Some(40_000), 2), (None, 2)] {
        let mut mon = monitor(installed(&stock, LOADER, "manager"));
        let mut run = mon.power_on();
        // The manager is loaded on the first pass after the 30 s and first called on the next one.
        assert!(run.passes(1) && run.m.advance(30_000).is_ok() && run.passes(1));
        run.m.write_memory(GATE, &[1]).unwrap();
        assert!(run.passes(3));
        match sleep_at {
            Some(at) => {
                let out = live(&mut run, How::Ddc(5, 0), at, at + 40_000);
                assert!(out.standby_at.is_some(), "{at}");
            }
            None => assert!(run.trial_end() && run.passes(10)),
        }
        assert_eq!(run.m.read_memory(manager::MANAGER, 1).unwrap(), [1], "{sleep_at:?}: still choosing");
        assert_eq!(run.m.read_memory(manager::MANAGER + 16, 4).unwrap(), [0; 4], "the code was not called");
        mon.power_off(&run);
        assert_eq!(mon.record()[4], left, "{sleep_at:?}");
    }
}
