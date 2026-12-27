//! What must hold for the module to be loaded at all: the record, the skip button, the header and the stock routines.
//! Every case here ends in stock firmware in the same power-on. Full boots; needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_support::*;

const BLANK: [u8; 6] = [0xFF; 6];

fn record(monitor: &Monitor, left: u8) -> [u8; 6] {
    let crc = &monitor.image.image()[MODULE_AT as usize + 4..][..2];
    [b'L', b'S', crc[0], crc[1], left, !left]
}

#[test]
#[ignore = "full boots to the main loop; needs the dump"]
fn a_healthy_module_takes_an_attempt_and_gets_it_back() {
    let stock = skip_unless!(stock());
    let mut monitor = monitor(installed(&stock, "safe_loader", "healthy"));
    let mut run = monitor.power_on();
    assert!(run.load_time());
    assert_eq!(run.phase(), PHASE_RUN);
    monitor.power_off(&run);
    assert_eq!(monitor.record(), record(&monitor, 2), "one of three attempts is taken before the first call");
    assert!(run.trial_end() && run.answers_ddc());
    monitor.power_off(&run);
    assert_eq!(monitor.record(), record(&monitor, 3), "healthy: all three again");
    for n in 0..4 {
        assert_eq!(session(&mut monitor), Boot::Active, "power-on {n}");
    }
}

#[test]
#[ignore = "full boots to the main loop; needs the dump"]
fn a_module_that_never_reports_healthy_gets_three_power_ons_then_a_new_module_gets_three() {
    let stock = skip_unless!(stock());
    let mut monitor = monitor(installed(&stock, "safe_loader", "silent"));
    for expected in [Boot::Active, Boot::Active, Boot::Active, Boot::Stock, Boot::Stock] {
        assert_eq!(session(&mut monitor), expected);
    }
    assert_eq!(monitor.record(), record(&monitor, 0));
    monitor.image = installed(&stock, "safe_loader", "healthy");
    assert_eq!(session(&mut monitor), Boot::Active, "another module CRC, a fresh set");
    assert_eq!(monitor.record(), record(&monitor, 3));
}

#[test]
#[ignore = "full boots to the main loop; needs the dump"]
fn holding_exit_at_any_pass_before_the_load_skips_the_module() {
    let stock = skip_unless!(stock());
    let monitor_ = monitor(installed(&stock, "safe_loader", "healthy"));
    // (what the button byte reads at the first pass, at the last pass before the delay ends, and after it)
    for (first, last, after, phase) in [
        (0x02, 0x00, 0x00, PHASE_OFF),
        (0x00, 0x02, 0x00, PHASE_OFF),
        (0xFF, 0x00, 0x00, PHASE_OFF), // a dead standby CPU reading all ones
        (0x00, 0x00, 0x02, PHASE_RUN), // too late: already loaded
        (0x10, 0x04, 0x00, PHASE_RUN), // other buttons do nothing
    ] {
        let mut run = monitor_.power_on();
        run.set_key(first);
        assert!(run.passes(2));
        run.set_key(last);
        assert!(run.passes(2));
        run.set_key(0);
        run.m.advance(30_000).unwrap();
        assert!(run.passes(3));
        run.set_key(after);
        assert!(run.passes(3));
        assert_eq!(run.phase(), phase, "keys {first:#x} {last:#x} {after:#x}");
        if phase == PHASE_OFF {
            assert_eq!(&run.m.eeprom_data().unwrap()[RECORD..][..6], BLANK, "no attempt is used up");
        }
    }
}

#[test]
#[ignore = "full boots to the main loop; needs the dump"]
fn a_bad_header_or_body_costs_no_attempt_and_stays_stock() {
    let stock = skip_unless!(stock());
    let base = with_variant(&stock, "safe_loader");
    let good = module("healthy");
    let mut cases: Vec<(&str, Vec<u8>)> = vec![("erased", vec![0xFF; good.len()]), ("zero", vec![0; good.len()])];
    for (what, at, bytes) in [
        ("magic", 0, &b"AEMX"[..]),
        ("crc", 4, &[0, 0, 0, 0]),
        ("application id", 8, &[1, 2, 3, 4]),
        ("load address", 12, &[0, 0, 0x20, 0]),
        ("length 0", 16, &[0, 0, 0, 0]),
        ("length over a sector", 16, &[0, 0x10, 0, 0]),
        ("length huge", 16, &[0xFF; 4]),
        ("entry past the end", 20, &[0, 1, 0, 0]),
        ("body bit", 33, &[0x55]),
    ] {
        let mut bad = good.clone();
        bad[at..at + bytes.len()].copy_from_slice(bytes);
        cases.push((what, bad));
    }
    cases.push(("half written", good[..good.len() - 6].to_vec()));
    let healthy = monitor(installed(&stock, "safe_loader", "healthy"));
    let mut whole = healthy.power_on();
    // One boot; each case swaps the module sector under a restored machine.
    let at_main = whole.m.snapshot();
    for (what, bytes) in cases {
        let mut image = base.clone();
        image.place_high(MODULE_AT, &bytes).unwrap();
        whole.m.restore(&at_main).unwrap();
        whole.m.set_flash(image.image()).unwrap();
        assert!(whole.load_time(), "{what}");
        assert_eq!(whole.phase(), PHASE_OFF, "{what}");
        assert_eq!(&whole.m.eeprom_data().unwrap()[RECORD..][..6], BLANK, "{what}");
    }
}

#[test]
#[ignore = "full boots to the main loop; needs the dump"]
fn a_stock_routine_that_does_nothing_or_bytes_that_are_not_ours_leave_stock() {
    let stock = skip_unless!(stock());
    let mut monitor_ = monitor(installed(&stock, "safe_loader", "healthy"));
    for (what, at) in [("EEPROM write does not take", EE_WRITE), ("EEPROM read returns nothing", EE_READ)] {
        let mut run = monitor_.power_on();
        run.stub_out(at);
        assert!(run.load_time() && run.answers_ddc(), "{what}");
        assert_eq!(run.phase(), PHASE_OFF, "{what}");
    }
    let someone_else = [1_u8, 2, 3, 4, 5, 6];
    monitor_.eeprom[RECORD..RECORD + 6].copy_from_slice(&someone_else);
    assert_eq!(session(&mut monitor_), Boot::Stock);
    assert_eq!(monitor_.record(), someone_else, "not written over");
}

#[test]
#[ignore = "full boots to the main loop; needs the dump"]
fn a_tick_counter_that_wraps_and_a_phase_that_is_garbage_are_harmless() {
    let stock = skip_unless!(stock());
    let monitor_ = monitor(installed(&stock, "safe_loader", "healthy"));
    let mut run = monitor_.power_on();
    let now = run.m.now().unwrap();
    run.m.advance(u32::MAX - now - 15_000).unwrap();
    // The loader started waiting on the pass the boot stopped after; move its start to just before the wrap too.
    let near = run.m.now().unwrap();
    assert_eq!(run.phase(), PHASE_WAIT);
    run.m.write_memory(STATE, &near.to_le_bytes()).unwrap();
    assert!(run.passes(2));
    assert_eq!(run.phase(), PHASE_WAIT);
    run.m.advance(20_000).unwrap(); // past the wrap, still inside the delay
    assert!(run.passes(2));
    assert_eq!(run.phase(), PHASE_WAIT);
    run.m.advance(11_000).unwrap();
    assert!(run.passes(3) && run.trial_end());
    assert_eq!(run.phase(), PHASE_RUN);
    let calls = run.calls();
    for garbage in [PHASE_IN_MODULE, 7, 0xFFFF_FFFF] {
        run.m.write_memory(STATE + 4, &garbage.to_le_bytes()).unwrap();
        assert!(run.passes(3) && run.answers_ddc(), "{garbage:#x}");
        assert_eq!(run.calls(), calls, "no call with phase {garbage:#x}");
    }
    // A run phase with a header gone wrong (a module can write there): no jump through it.
    run.m.write_memory(STATE + 4, &PHASE_RUN.to_le_bytes()).unwrap();
    run.m.write_memory(STATE + 0x24, &[0xFF; 4]).unwrap();
    assert!(run.passes(3) && run.answers_ddc());
    assert_eq!((run.phase(), run.calls()), (PHASE_OFF, calls));
}
