//! The manager with its two copies of code: which copy runs, what a missing or damaged one
//! comes to, what it tells the loader, the skip command and the Exit button. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_machine::{DdcHost, ScratchFlash};
use emu_testkit::skip_unless;
use safe_loader_support::manager::*;
use safe_loader_support::*;

const BLANK: [u8; 8] = [0xFF; 8];

/// Three power-ons, each with `want` running (or nothing), healthy every time, nothing set aside.
fn healthy(mut mon: Monitor, want: Saw, errors: Option<[u8; 2]>, what: &str) {
    for n in 0..3 {
        let mut run = mon.power_on();
        assert_eq!(live_on(&mut run), want, "{what}, power-on {n}");
        assert_eq!(run.flags(), 0, "{what}");
        if let Some(e) = errors {
            assert_eq!(run.errors(), e, "{what}");
        }
        mon.power_off(&run);
        assert_eq!(mon.record()[4], 3, "{what}: the loader got its three attempts back");
    }
    assert_eq!(mon.ban(), BLANK, "{what}");
}

fn good(stock: &ScratchFlash, a_seq: u32, b_seq: u32) -> Monitor {
    let body = code("healthy");
    monitor(image(stock, "safe_loader", &pack(&body, COPY_A, a_seq), &pack(&body, COPY_B, b_seq)))
}

#[test]
#[ignore = "full boots; needs the dump"]
fn the_higher_sequence_runs_and_a_tie_goes_to_a() {
    let stock = skip_unless!(stock());
    healthy(good(&stock, 2, 1), Saw::Runs('A'), Some([0, 0]), "A newer");
    healthy(good(&stock, 1, 2), Saw::Runs('B'), Some([0, 0]), "B newer");
    healthy(good(&stock, 5, 5), Saw::Runs('A'), Some([0, 0]), "tie");
}

#[test]
#[ignore = "full boots; needs the dump"]
fn a_missing_or_damaged_copy_ends_in_the_other() {
    let stock = skip_unless!(stock());
    let body = code("healthy");
    let a = pack(&body, COPY_A, 1);
    // B is the newer one and is broken in one way at a time: (name, block, B's error code).
    let b = pack(&body, COPY_B, 2);
    let mut flipped = b.clone();
    *flipped.last_mut().unwrap() ^= 1;
    let cases: [(&str, Vec<u8>, u8); 14] = [
        ("erased", Vec::new(), 1),
        ("zeros", vec![0; 64], 1),
        ("half written", b[..36].to_vec(), 9),
        ("one body bit", flipped, 9),
        ("magic", patched(b.clone(), 0, b"XXXX"), 1),
        ("another application", patched(b.clone(), 8, &[1, 0, 0, 0]), 2),
        ("load address", patched(b.clone(), 12, &(FEATURE + 4).to_le_bytes()), 3),
        ("length zero", patched(b.clone(), 16, &[0; 4]), 4),
        ("length past the reservation", patched(b.clone(), 16, &(FEATURE_MAX as u32 + 1).to_le_bytes()), 4),
        ("entry outside", patched(b.clone(), 20, &(body.len() as u32).to_le_bytes()), 5),
        ("the other slot's address", patched(b.clone(), 28, &[0xA1]), 6),
        ("RAM less than the body", patched(b.clone(), 30, &[0, 0]), 7),
        ("no interface version", patched(b.clone(), 29, &[0]), 10),
        ("a newer interface", patched(b.clone(), 29, &[2]), 10),
    ];
    for (name, block, error) in cases {
        let mon = monitor(image(&stock, "safe_loader", &a, &block));
        healthy(mon, Saw::Runs('A'), Some([0, error]), name);
    }
}

#[test]
#[ignore = "full boots; needs the dump"]
fn with_no_usable_copy_the_monitor_is_stock_and_the_manager_healthy() {
    let stock = skip_unless!(stock());
    healthy(with_codes(&stock, "", ""), Saw::NoCode, Some([1, 1]), "both missing");
    let body = code("healthy");
    let (mut a, mut b) = (pack(&body, COPY_A, 2), pack(&body, COPY_B, 1));
    *a.last_mut().unwrap() ^= 1;
    b[0] ^= 1;
    healthy(monitor(image(&stock, "safe_loader", &a, &b)), Saw::NoCode, Some([9, 1]), "both damaged");
}

#[test]
#[ignore = "full boots; needs the dump"]
fn a_copy_as_large_as_the_reservation_loads() {
    let stock = skip_unless!(stock());
    let mut body = code("healthy");
    body.extend((body.len()..FEATURE_MAX).map(|i| (i * 7) as u8));
    let mon = monitor(image(&stock, "safe_loader", &pack(&body, COPY_A, 1), &[]));
    let mut run = mon.power_on();
    assert!(run.load_time() && run.passes(70));
    assert_eq!((run.manager_phase(), run.calls() > 60), (ACTIVE, true));
    assert_eq!(run.m.read_memory(FEATURE, FEATURE_MAX).unwrap(), body);
}

#[test]
#[ignore = "full boots; needs the dump"]
fn the_manager_writes_nothing_between_the_loader_and_its_own_area() {
    let stock = skip_unless!(stock());
    let mon = with_codes(&stock, "healthy", "healthy");
    let mut run = mon.power_on();
    // Recipe RAM (0x533540..0x533600) and what follows it, up to the manager's header scratch.
    let junk: Vec<u8> = (0..0x0053_3FA0_u32 - 0x0053_3540).map(|i| (i * 13 + 1) as u8).collect();
    run.m.write_memory(0x0053_3540, &junk).unwrap();
    assert_eq!(live_on(&mut run), Saw::Runs('A'));
    assert_eq!(run.m.read_memory(0x0053_3540, junk.len()).unwrap(), junk);
}

/// `loader.s` keeps the record it read back at this address, and the module's CRC at the other: the manager reads
/// both. A loader that moved them would leave it in safe mode for good.
#[test]
#[ignore = "full boots; needs the dump"]
fn the_loader_still_keeps_what_the_manager_reads() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "healthy", "healthy");
    for n in 0..2 {
        let mut run = mon.power_on();
        assert!(run.load_time() && run.passes(5), "power-on {n}");
        let record = run.m.read_memory(0x0053_3528, 6).unwrap();
        assert_eq!(&record[..2], b"LS");
        assert_eq!(&record[4..], [2, 0xFD]);
        assert_eq!(record[2..4], run.m.read_memory(0x0053_2504, 2).unwrap());
        assert_eq!(run.m.read_memory(MANAGER + 41, 1).unwrap(), [2]);
        assert!(run.trial_end());
        mon.power_off(&run);
    }
}

#[test]
#[ignore = "full boots; needs the dump"]
fn fe40_stops_the_calls() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "healthy", "healthy");
    let mut run = mon.power_on();
    assert!(run.load_time() && run.passes(5));
    DdcHost::new(&mut run.m, &[]).set_vcp(0xEA, 0xFE40, 0).unwrap();
    assert!(run.passes(2));
    assert_eq!(run.manager_phase(), SKIPPED);
    let calls = run.m.read_memory(MANAGER + 16, 4).unwrap();
    assert!(run.passes(20));
    assert_eq!(run.m.read_memory(MANAGER + 16, 4).unwrap(), calls);
    // The code had vouched before the stop: still healthy.
    assert!(run.trial_end());
    mon.power_off(&run);
    assert_eq!(mon.record()[4], 3);
}

#[test]
#[ignore = "full boots; needs the dump"]
fn holding_exit_loads_nothing_and_leaves_both_records() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "crash", "healthy");
    let mut run = mon.power_on();
    run.set_key(0x02);
    assert!(run.passes(2));
    run.set_key(0);
    assert!(run.load_time() && run.trial_end() && run.passes(30) && run.answers_ddc());
    assert_eq!(run.phase(), PHASE_OFF);
    mon.power_off(&run);
    assert_eq!((mon.record(), mon.ban()), ([0xFF; 6], BLANK));
}
