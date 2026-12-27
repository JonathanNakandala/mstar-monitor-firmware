//! The boot patcher, which has nothing to fall back on: what it reads, what it writes, and that a single wrong input
//! leaves it writing nothing but its own state. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_support::*;

/// What the patcher may change, as bytes, plus its three state words.
fn targets(run: &Run) -> (Vec<u8>, Vec<u8>, Vec<u8>) {
    let m = |at, len| run.m.read_memory(at, len).unwrap();
    (m(LAST_CALL, 4), m(HEAP_WORD, 4), m(PROTECT_CALL, 4))
}

#[test]
#[ignore = "partial boots to the loader entry; needs the dump"]
fn every_single_wrong_input_stops_the_patcher() {
    let stock = skip_unless!(stock());
    let monitor = monitor(with_variant(&stock, "safe_loader"));
    let mut run = monitor.power_on_to(PATCHER, |_| {});
    let stock_bytes = targets(&run);
    let at_entry = run.m.snapshot();
    let inputs = (LAST_CALL..LAST_CALL + 4).chain(HEAP_WORD..HEAP_WORD + 4);
    // Untouched inputs: exactly the intended words change.
    run.m.write_memory(STATE, &[0xA5; 12]).unwrap();
    run.m.run_until(&[ENTRY_DONE], 100_000).unwrap();
    let patched = targets(&run);
    assert_ne!(patched.0, stock_bytes.0);
    assert_eq!(patched.1, 0x0054_24F0_u32.to_le_bytes());
    assert_eq!(patched.2, stock_bytes.2, "the memory protection stays");
    assert_eq!(run.m.read_memory(STATE, 12).unwrap(), [0; 12]);
    for at in inputs {
        run.m.restore(&at_entry).unwrap();
        let was = run.m.read_memory(at, 1).unwrap()[0];
        run.m.write_memory(at, &[was ^ 0x10]).unwrap();
        let before = targets(&run);
        run.m.run_until(&[ENTRY_DONE], 100_000).unwrap();
        assert_eq!(targets(&run), before, "input {at:#x} wrong");
    }
}

#[test]
#[ignore = "partial boot then on to the main loop; needs the dump"]
fn a_patcher_that_declines_leaves_a_stock_monitor() {
    let stock = skip_unless!(stock());
    let monitor = monitor(installed(&stock, "safe_loader", "healthy"));
    let mut run = monitor.power_on_to(PATCHER, |_| {});
    // A heap break word that is not stock: another application build, say. The boot goes on with the stock value
    // put back afterwards, so the only difference left is that nothing was patched.
    let stock_break = run.m.read_memory(HEAP_WORD, 4).unwrap();
    run.m.write_memory(HEAP_WORD, &[1, 2, 3, 4]).unwrap();
    run.m.run_until(&[ENTRY_DONE], 100_000).unwrap();
    run.m.write_memory(HEAP_WORD, &stock_break).unwrap();
    run.m.run_until(&[MAIN], 900_000_000).unwrap();
    assert!(run.load_time() && run.trial_end() && run.answers_ddc());
    assert_eq!(run.phase(), 0, "the loader's tick never ran");
    assert_eq!(&run.m.eeprom_data().unwrap()[RECORD..][..6], [0xFF; 6]);
}
