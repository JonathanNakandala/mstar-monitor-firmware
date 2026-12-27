//! The watchdog model (`docs/watchdog.md`): the block on its own, a patch loop that arms it on the stock Dell image, and
//! the fault frame of the Dell's own exception stub.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_devices::timer_block::TimerClock;
use emu_devices::watchdog_block::{WATCHDOG_BASE as W, WatchdogBlock};
use emu_machine::{Board, Machine};
use emu_testkit::repo_file;
use std::cell::Cell;
use std::rc::Rc;

/// 2000 instructions per millisecond; 12000 counts are 1 ms.
fn block() -> (WatchdogBlock, TimerClock) {
    let clock: TimerClock = Rc::new(Cell::new(0));
    (WatchdogBlock::new(Rc::clone(&clock), 2000).unwrap(), clock)
}

#[test]
fn it_expires_unless_fed_and_stays_expired() {
    let (mut w, clock) = block();
    clock.set(1_000_000);
    assert!(!w.expired(), "off until a period is written");
    w.store(W + 0x10, 2, 12_000).unwrap();
    clock.set(1_001_999);
    w.store(W, 1, 1).unwrap();
    clock.set(1_003_998);
    assert_eq!(w.report(), None, "the feed restarted the count");
    clock.set(1_003_999);
    let report = w.report().unwrap();
    assert!(report.contains("within 1 ms") && report.contains("(1 feeds)"), "{report}");
    w.store(W, 1, 1).unwrap();
    w.store(W + 0x10, 2, 0).unwrap();
    assert!(w.expired(), "a late feed or disable changes nothing");
}

#[test]
fn a_zero_period_disables_it() {
    let (mut w, clock) = block();
    w.store(W + 0x10, 2, 0x1B00).unwrap();
    w.store(W + 0x14, 2, 0x00B7).unwrap();
    assert_eq!((w.period(), w.load(W + 0x10, 4), w.load(W, 2)), (12_000_000, Ok(0x1B00), Ok(0)));
    w.store(W + 0x10, 2, 0).unwrap();
    w.store(W + 0x14, 2, 0).unwrap();
    clock.set(u64::MAX - 1);
    assert!(!w.expired());
    assert!(w.load(W + 0x18, 2).is_err());
}

fn dell() -> Option<Vec<u8>> {
    emu_core::dump::read(repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()
}

fn machine(image: &[u8], watchdog: bool) -> Machine {
    let mut m = Machine::from_board(image, Board::dell().unwrap()).unwrap();
    if watchdog {
        m.attach_watchdog().unwrap();
        m.attach_watchdog().unwrap();
    }
    m
}

fn stage2(m: &mut Machine) {
    let stage2 = Board::dell().unwrap().boot.stage2.unwrap();
    m.run_until(&[stage2], 400_000_000).unwrap();
}

/// Arms the low half of the period through the bus, as a store by the firmware would.
fn arm(m: &mut Machine, counts: u16) {
    m.write_memory(W + 0x10, &counts.to_le_bytes()).unwrap();
}

#[test]
fn an_unfed_watchdog_stops_the_run_at_the_same_instruction_every_time() {
    let Some(image) = dell() else { return };
    let run = || {
        let mut m = machine(&image, true);
        stage2(&mut m);
        let start = m.cpu.icount;
        arm(&mut m, 12_000);
        let error = m.step(1_000_000).unwrap_err().to_string();
        assert_eq!(m.cpu.icount - start, 2000, "{error}");
        assert_eq!(m.step(10).unwrap_err().to_string(), error, "it stays stopped");
        error
    };
    let first = run();
    assert!(first.contains("watchdog expired"), "{first}");
    assert_eq!(first, run());
}

#[test]
fn the_state_is_part_of_the_snapshot_and_nothing_else_changes() {
    let Some(image) = dell() else { return };
    let mut m = machine(&image, true);
    stage2(&mut m);
    arm(&mut m, 60_000);
    m.step(4000).unwrap();
    let snapshot = m.snapshot();
    let mut copy = machine(&image, true);
    copy.restore(&snapshot).unwrap();
    assert_eq!(copy.snapshot(), snapshot);
    let (a, b) = (m.step(1_000_000).unwrap_err(), copy.step(1_000_000).unwrap_err());
    assert_eq!(a, b);

    let mut timer_only = Machine::from_board(&image, Board::dell().unwrap()).unwrap();
    timer_only.attach_timer().unwrap();
    assert!(timer_only.restore(&snapshot).is_err());
    stage2(&mut timer_only);
    let plain = timer_only.snapshot();
    assert!(!plain.ends_with(b"EMWDOG01") && snapshot.ends_with(b"EMWDOG01"));
    assert!(copy.restore(&plain).unwrap_err().to_string().contains("watchdog"));
}

/// The Dell's own vector 2 stub (flash 0x30280, copied to its run address) is run up to its jump to the handler.
#[test]
fn the_dell_stub_builds_the_frame_the_decoder_reads() {
    let Some(image) = dell() else { return };
    let mut m = machine(&image, false);
    stage2(&mut m);
    m.write_memory(0x0020_0200, &image[0x3_0280..0x3_0380]).unwrap();
    let mut regs: [u32; 32] = std::array::from_fn(|i| 0x1100 + i as u32);
    (regs[0], regs[1]) = (0, 0x0050_0000);
    m.set_registers(&regs, Some(0x0020_0200));
    m.run_until(&[0x002d_f254], 100).unwrap();
    let frames = m.exception_frames();
    let f = frames.first().expect("a frame at r1");
    assert_eq!((f.at, f.vector, f.name()), (0x0050_0000 - 0x11c, 2, "bus error"));
    assert_eq!(f.r, regs);
}

/// Stock Dell only ever disables the watchdog, so a long run with the model on never trips it.
#[test]
fn a_stock_run_never_arms_it() {
    let Some(image) = dell() else { return };
    let mut m = machine(&image, true);
    m.step(120_000_000).unwrap();
    let state = m.watchdog_state().unwrap();
    assert_eq!((state.regs[4], state.regs[5], state.feeds), (0, 0, 0));
}
