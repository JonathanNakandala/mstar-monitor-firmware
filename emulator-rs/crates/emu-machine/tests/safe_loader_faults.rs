//! Fault injection: modules that crash, hang or break their contract, early or after the trial, each followed over a
//! run of power cycles. What comes of each is in `firmware/loader/README.md`. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_support::*;

fn follow(name: &str) -> Option<(Vec<Boot>, Monitor)> {
    let stock = stock()?;
    let mut monitor = monitor(installed(&stock, "safe_loader", name));
    let boots: Vec<Boot> = (0..5).map(|_| session(&mut monitor)).collect();
    println!("{name}: {boots:?} record {:02x?}", monitor.record());
    Some((boots, monitor))
}

/// Three power-ons die, then the loader gives up for good.
fn contained(name: &str) {
    let (boots, _) = skip_unless!(follow(name));
    assert_eq!(boots, [Boot::Dead, Boot::Dead, Boot::Dead, Boot::Stock, Boot::Stock], "{name}");
}

macro_rules! contained {
    ($($test:ident => $name:literal),*) => {$(
        #[test]
        #[ignore = "five full boots; needs the dump"]
        fn $test() {
            contained($name);
        }
    )*};
}

contained!(
    a_store_to_unmapped_memory => "crash",
    a_misaligned_load => "misaligned",
    a_jump_to_nowhere => "wild_jump",
    a_loop_that_never_returns => "hang",
    a_moved_stack_pointer => "bad_stack"
);

#[test]
#[ignore = "five full boots; needs the dump"]
fn overwritten_registers() {
    let (boots, _) = skip_unless!(follow("clobber"));
    // Whatever the application does with its lost registers, the loader ends in stock or keeps counting down.
    assert_eq!(boots[3..], [Boot::Stock, Boot::Stock]);
}

#[test]
#[ignore = "five full boots; needs the dump"]
fn overwritten_loader_state() {
    let (boots, _) = skip_unless!(follow("state_wipe"));
    assert_eq!(boots, [Boot::Stock; 5], "the loader drops the module and never counts it healthy");
}

/// The limit of the design: once the trial has passed, the attempts are back and nothing counts a later fault.
fn not_contained(name: &str) {
    let (boots, mut monitor) = skip_unless!(follow(name));
    assert_eq!(boots, [Boot::Dead; 5], "{name}: every power-on dies");
    // The way out without tools: hold Exit while it starts.
    let mut run = monitor.power_on();
    run.set_key(0x02);
    assert!(run.passes(2));
    run.set_key(0);
    assert!(run.load_time() && run.trial_end() && run.passes(30) && run.answers_ddc());
    assert_eq!(run.phase(), PHASE_OFF);
    monitor.power_off(&run);
}

#[test]
#[ignore = "six full boots; needs the dump"]
fn a_crash_after_the_trial() {
    not_contained("late_crash");
}

#[test]
#[ignore = "six full boots; needs the dump"]
fn a_hang_after_the_trial() {
    not_contained("late_hang");
}

#[test]
#[ignore = "four full boots; needs the dump"]
fn a_crash_before_the_trial_ends_is_counted_even_late_in_it() {
    let stock = skip_unless!(stock());
    let mut monitor = monitor(installed(&stock, "safe_loader", "late_crash"));
    for n in 0..3 {
        let mut run = monitor.power_on();
        assert!(run.load_time(), "power-on {n}");
        assert!(!run.passes(40), "call 20 faults, inside the 60 s");
        monitor.power_off(&run);
    }
    assert_eq!(session(&mut monitor), Boot::Stock);
}

#[test]
#[ignore = "a full boot per power cut; needs the dump"]
fn a_power_cut_at_each_point_of_a_session_never_grants_more_than_three_tries() {
    let stock = skip_unless!(stock());
    let mut monitor = monitor(installed(&stock, "safe_loader", "crash"));
    // Cut before the load: no attempt used.
    for passes in [0, 1] {
        let mut run = monitor.power_on();
        assert!(run.passes(passes));
        monitor.power_off(&run);
        assert_eq!(monitor.record(), [0xFF; 6]);
    }
    // Cut at any time after it (the module has crashed): one attempt used each time.
    for left in [2, 1, 0] {
        assert_eq!(session(&mut monitor), Boot::Dead);
        assert_eq!(monitor.record()[4], left);
    }
    assert_eq!(session(&mut monitor), Boot::Stock);
}
