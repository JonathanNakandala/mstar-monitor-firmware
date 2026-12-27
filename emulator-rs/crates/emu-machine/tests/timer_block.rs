//! The timer model on its own, under the stock Dell and LG loaders, and across a snapshot.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

use emu_devices::timer_block::{DELAY_TIMER_BASE as T, TimerBlock, TimerClock};
use emu_machine::{Board, Machine, TimerDelay, WATCH_WRITE, WatchAction, digest, embedded};
use emu_testkit::repo_file;
use std::cell::Cell;
use std::rc::Rc;

fn timer() -> (TimerBlock, TimerClock) {
    let clock: TimerClock = Rc::new(Cell::new(0));
    (TimerBlock::new(T, Rc::clone(&clock), 2000).unwrap(), clock)
}

#[test]
fn one_shot_matches_after_the_limit_and_stops() {
    let (mut t, clock) = timer();
    assert_eq!(t.load(T + 4, 2), Ok(0), "never started");
    t.store(T + 8, 2, 12_000).unwrap();
    t.store(T + 0xC, 2, 0).unwrap();
    clock.set(100);
    t.store(T, 2, 2).unwrap();
    clock.set(100 + 1999);
    assert_eq!((t.load(T + 4, 2), t.count()), (Ok(0), 11_994));
    clock.set(100 + 2000);
    assert_eq!((t.load(T + 4, 2), t.count()), (Ok(1), 12_000));
    clock.set(1_000_000);
    assert_eq!((t.load(T + 0x10, 2), t.load(T + 0x14, 2)), (Ok(12_000), Ok(0)));
    assert_eq!(t.delays().len(), 1);
    assert_eq!(t.delays()[0].seen, Some(2100));
    t.store(T, 2, 2).unwrap();
    assert_eq!(t.load(T + 4, 2), Ok(0), "a new trigger clears the match");
}

#[test]
fn free_run_rolls_over_and_zero_disables() {
    let (mut t, clock) = timer();
    t.store(T + 8, 2, 59).unwrap();
    t.store(T, 2, 1).unwrap();
    clock.set(10);
    assert_eq!((t.count(), t.matched()), (0, true));
    t.store(T, 2, 0).unwrap();
    assert_eq!((t.count(), t.matched()), (0, false));
    assert!(t.load(T + 0x18, 2).is_err());
    assert!(t.delays().is_empty());
}

#[test]
fn byte_and_word_accesses_see_the_same_registers() {
    let (mut t, _clock) = timer();
    t.store(T + 0xC, 2, 0x0012).unwrap();
    t.store(T + 8, 1, 0x34).unwrap();
    t.store(T + 9, 1, 0x56).unwrap();
    assert_eq!((t.load(T + 8, 4), t.load(T + 0xC, 4)), (Ok(0x5634), Ok(0x0012)));
}

fn dell_image() -> Option<Vec<u8>> {
    emu_core::dump::read(repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()
}

fn machine(image: &[u8], board: Board, timer: bool) -> Machine {
    let mut m = Machine::from_board(image, board).unwrap();
    if timer {
        m.attach_timer().unwrap();
        m.attach_timer().unwrap();
    }
    m
}

/// Boots to `stage2` with the model, optionally with an observer installed (the observed run path).
fn boot(image: &[u8], board: Board, observed: bool) -> (u64, Vec<TimerDelay>) {
    let stage2 = board.boot.stage2.unwrap();
    let mut m = machine(image, board, true);
    if observed {
        m.add_watch(T, 0x10, WATCH_WRITE, WatchAction::Log).unwrap();
    }
    m.run_until(&[stage2], 400_000_000).unwrap();
    assert!(!observed || m.watch_hit_count() > 0, "the observer sees the timer writes");
    (m.cpu.icount, m.timer_delays())
}

fn check(image: &[u8], board: fn() -> Board, label: &str) {
    let a = boot(image, board(), false);
    assert_eq!(a, boot(image, board(), false), "{label}: not deterministic");
    assert_eq!(a, boot(image, board(), true), "{label}: an observer changes the timing");
    let (icount, delays) = a;
    let per_ms = board().interrupt.instructions_per_tick;
    let mut limits = std::collections::BTreeMap::new();
    for d in &delays {
        *limits.entry(d.limit).or_insert(0u32) += 1;
        let due = d.start + (u64::from(d.limit) * per_ms).div_ceil(12_000);
        let seen = d.seen.expect("every delay is waited for");
        assert!(seen >= due && seen < due + 16, "{label}: {d:?} due {due}");
        assert_eq!(d.limit % 12, 0, "{label}: a whole number of microseconds");
    }
    assert!(!delays.is_empty(), "{label}: the loader uses the timer");
    let mut base = machine(image, board(), false);
    let stage2 = board().boot.stage2.unwrap();
    base.run_until(&[stage2], 400_000_000).unwrap();
    assert!(base.timer_delays().is_empty());
    eprintln!(
        "{label}: {} delays, limits in counts {limits:?}, stage 2 at {icount} (constant poll: {})",
        delays.len(),
        base.cpu.icount
    );
    assert!(icount >= base.cpu.icount);
}

#[test]
fn the_dell_loader_gets_its_delays() {
    let Some(image) = dell_image() else { return };
    check(&image, || Board::dell().unwrap(), "dell-up2718q");
}

#[test]
fn the_lg_loader_gets_its_delays() {
    let Some(path) = repo_file("firmware-library/lg-27gl850-first-2mb.bin") else { return };
    let Ok(image) = emu_core::dump::read(path) else { return };
    check(&image, || embedded("lg-27gl850").unwrap(), "lg-27gl850");
}

fn state(m: &mut Machine) -> [u8; 32] {
    digest(&m.state_fields_with(false, true))
}

#[test]
fn a_snapshot_inside_a_delay_resumes_it() {
    let Some(image) = dell_image() else { return };
    let board = || Board::dell().unwrap();
    let mut probe = machine(&image, board(), true);
    probe.run_until(&[board().boot.stage2.unwrap()], 400_000_000).unwrap();
    let long = probe.timer_delays().into_iter().find(|d| d.limit == 120_000).expect("a 10 ms delay");

    let mut m = machine(&image, board(), true);
    m.step(long.start + 5000).unwrap();
    let snapshot = m.snapshot();
    let mut copy = machine(&image, board(), true);
    copy.restore(&snapshot).unwrap();
    assert_eq!(copy.snapshot(), snapshot);
    m.step(30_000).unwrap();
    copy.step(30_000).unwrap();
    assert_eq!((copy.cpu.icount, state(&mut copy)), (m.cpu.icount, state(&mut m)));

    // Model on and model off do not mix, and without the model the bytes have no footer.
    let mut off = machine(&image, board(), false);
    assert!(off.restore(&snapshot).unwrap_err().to_string().contains("timer"));
    let plain = off.snapshot();
    assert!(!plain.ends_with(b"EMTIMER1") && snapshot.ends_with(b"EMTIMER1"));
    assert!(copy.restore(&plain).unwrap_err().to_string().contains("timer"));
    assert!(copy.restore(&snapshot[..snapshot.len() - 20]).is_err());
}
