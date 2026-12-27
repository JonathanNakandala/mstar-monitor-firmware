//! Snapshot and restore at the application entry on the real stock image (needs the flash dump; `#[ignore]`d, about half
//! a minute in release): restore then run equals run, and the cost of both is reported.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::cast_precision_loss
)]

mod common;

use common::{rss_mib, stock_image};
use emu_machine::{Machine, Phase, dram_pages};
use emu_testkit::skip_unless;
use std::time::Instant;

#[test]
#[ignore = "boots to the application entry (68 million instructions); run in release"]
fn restore_at_the_application_entry_then_run_equals_run() {
    let flash = skip_unless!(stock_image());
    let mut m = Machine::from_flash(&flash).unwrap();
    let started = Instant::now();
    m.run_to_phase(Phase::App).unwrap();
    let boot = started.elapsed().as_secs_f64();
    eprintln!(
        "boot: {} instructions in {boot:.1} s ({:.2} M instr/s), RSS {:?} MiB",
        m.cpu.icount,
        m.cpu.icount as f64 / boot / 1e6,
        rss_mib()
    );

    let started = Instant::now();
    let snap = m.snapshot();
    eprintln!(
        "snapshot: {:.0} ms, {:.1} MiB, {} DRAM pages",
        started.elapsed().as_secs_f64() * 1e3,
        snap.len() as f64 / 1_048_576.0,
        dram_pages(&m)
    );
    let at_entry = m.state_fields();

    m.step(3_000_000).unwrap();
    let first_run = m.state_fields();
    assert_ne!(first_run, at_entry);

    let started = Instant::now();
    m.restore(&snap).unwrap();
    eprintln!("restore: {:.0} ms, RSS {:?} MiB", started.elapsed().as_secs_f64() * 1e3, rss_mib());
    assert_eq!(m.state_fields(), at_entry);
    assert_eq!(m.cpu.pc, 0x29_DD5B);

    m.step(3_000_000).unwrap();
    assert_eq!(m.state_fields(), first_run, "restoring then running must equal running");
    eprintln!(
        "after the application entry: milestones {:?}, interrupts {}, skipped delays {}",
        m.milestones(),
        m.interrupts(),
        m.skipped_delays()
    );
}
