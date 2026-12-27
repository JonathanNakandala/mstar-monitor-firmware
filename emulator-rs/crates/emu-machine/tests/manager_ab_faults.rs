//! Faulty code in the manager's slots, each followed over power cycles: the good copy takes over and the faulty one is
//! set aside, or the loader ends in stock. The loader's test modules are the code. Needs the dump.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stdout)]

mod flash_boot_support;
mod safe_loader_support;

use emu_testkit::skip_unless;
use safe_loader_support::manager::*;
use safe_loader_support::*;

use Saw::{Dead, NoCode, Runs, Stock};

const BLANK: [u8; 8] = [0xFF; 8];

/// What each power-on came to, with the flags and the attempts left, and the monitor afterwards.
type Followed = (Vec<(Saw, u8, u8)>, Monitor);

/// Five power-ons with `name` as the newer code and good code beside it.
fn follow(name: &str) -> Option<Followed> {
    let stock = stock()?;
    let mut mon = with_codes(&stock, name, "healthy");
    let seen: Vec<_> = (0..5).map(|_| boot(&mut mon)).collect();
    println!("{name}: (saw, flags, left) {seen:?} ban {:02x?}", mon.ban());
    Some((seen, mon))
}

/// One bad start, then the other copy for good: first in safe mode, then as usual.
fn replaced(name: &str, first: Saw) {
    let (seen, mon) = skip_unless!(follow(name));
    assert_eq!(seen[0], (first, 0, 2), "{name}");
    assert_eq!(seen[1], (Runs('B'), SAFE | ASIDE, 3), "{name}");
    assert_eq!(seen[2..], [(Runs('B'), ASIDE, 3); 3], "{name}");
    assert_eq!(&mon.ban()[..2], b"LB");
    assert_eq!(mon.ban()[4..], identity(&pack(&code(name), COPY_A, 2)), "{name}");
}

macro_rules! replaced {
    ($($test:ident => $name:literal, $first:expr);*) => {$(
        #[test]
        #[ignore = "five full boots; needs the dump"]
        fn $test() {
            replaced($name, $first);
        }
    )*};
}

replaced!(
    a_store_to_unmapped_memory => "crash", Dead('A');
    a_misaligned_load => "misaligned", Dead('A');
    a_jump_to_nowhere => "wild_jump", Dead('A');
    a_loop_that_never_returns => "hang", Dead('A');
    a_moved_stack_pointer => "bad_stack", Dead('A');
    overwritten_registers => "clobber", Dead('A');
    overwritten_loader_state => "state_wipe", Stock;
    code_that_never_reports_healthy => "silent", Runs('A')
);

#[test]
#[ignore = "five full boots; needs the dump"]
fn both_copies_crashing_end_in_stock() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "crash", "hang");
    assert_eq!(boots(&mut mon, 5), [Dead('A'), Dead('B'), Dead('B'), Stock, Stock]);
}

#[test]
#[ignore = "five full boots per case; needs the dump"]
fn a_crashing_copy_with_nothing_beside_it_ends_in_stock() {
    let stock = skip_unless!(stock());
    for name in ["crash", "hang"] {
        let mut mon = with_codes(&stock, name, "");
        assert_eq!(boots(&mut mon, 5), [Dead('A'), Dead('A'), Dead('A'), Stock, Stock], "{name}");
        assert_eq!(mon.ban(), BLANK, "{name}: the only copy is not set aside");
        // The older slot too.
        let mut mon = with_codes(&stock, "", name);
        assert_eq!(boots(&mut mon, 5), [Dead('B'), Dead('B'), Dead('B'), Stock, Stock], "{name}");
    }
}

#[test]
#[ignore = "five full boots; needs the dump"]
fn a_crashing_copy_beside_a_damaged_one_ends_in_stock() {
    let stock = skip_unless!(stock());
    let mut b = pack(&code("healthy"), COPY_B, 1);
    *b.last_mut().unwrap() ^= 1;
    let mut mon = monitor(image(&stock, "safe_loader", &pack(&code("crash"), COPY_A, 2), &b));
    assert_eq!(boots(&mut mon, 5), [Dead('A'), Dead('A'), Dead('A'), Stock, Stock]);
    assert_eq!(mon.ban(), BLANK, "nothing is set aside without a good replacement");
}

#[test]
#[ignore = "full boots; needs the dump"]
fn a_new_copy_runs_after_one_was_set_aside_and_is_set_aside_itself_if_it_crashes() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "crash", "healthy");
    assert_eq!(boots(&mut mon, 3), [Dead('A'), Runs('B'), Runs('B')]);
    // A good update over the set-aside copy.
    put_slot(&mut mon.image, COPY_A, &pack(&code("healthy"), COPY_A, 3));
    assert_eq!(boots(&mut mon, 2), [Runs('A'), Runs('A')]);
    // A bad one over the older slot: now that one is set aside.
    let bad = pack(&code("hang"), COPY_B, 4);
    put_slot(&mut mon.image, COPY_B, &bad);
    assert_eq!(boots(&mut mon, 3), [Dead('B'), Runs('A'), Runs('A')]);
    assert_eq!(mon.ban()[4..], identity(&bad));
}

/// The record holds one copy. With one set aside, a second failure is left to the loader.
#[test]
#[ignore = "full boots; needs the dump"]
fn a_second_bad_copy_while_one_is_aside_ends_in_stock() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "crash", "healthy");
    assert_eq!(boots(&mut mon, 2), [Dead('A'), Runs('B')]);
    put_slot(&mut mon.image, COPY_B, &pack(&code("crash"), COPY_B, 3));
    assert_eq!(boots(&mut mon, 4), [Dead('B'), Dead('B'), Dead('B'), Stock]);
}

/// Mains pulled inside the trial looks like a failed start: the newer copy is set aside though it is good. A rewrite
/// (any new sequence number) brings it back.
#[test]
#[ignore = "full boots; needs the dump"]
fn mains_pulled_in_the_trial_sets_a_good_copy_aside_until_it_is_rewritten() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "healthy", "healthy");
    let mut run = mon.power_on();
    assert!(run.load_time() && run.passes(5));
    mon.power_off(&run);
    assert_eq!(boots(&mut mon, 2), [Runs('B'), Runs('B')]);
    put_slot(&mut mon.image, COPY_A, &pack(&code("healthy"), COPY_A, 3));
    assert_eq!(boots(&mut mon, 2), [Runs('A'), Runs('A')]);
}

/// Someone else's bytes where our record goes: not written, and the fall back is never counted healthy, so the loader
/// still ends it.
#[test]
#[ignore = "full boots; needs the dump"]
fn a_foreign_record_is_left_alone_and_ends_in_stock() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "crash", "healthy");
    mon.eeprom[BAN..BAN + 8].copy_from_slice(b"DELLDATA");
    assert_eq!(boots(&mut mon, 5), [Dead('A'), Runs('B'), Runs('B'), Stock, Stock]);
    assert_eq!(&mon.ban(), b"DELLDATA");
}

#[test]
#[ignore = "full boots; needs the dump"]
fn a_torn_record_sets_nothing_aside_and_is_rewritten() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "healthy", "healthy");
    let mut torn = [0xFF_u8; 8];
    torn[..2].copy_from_slice(b"LB");
    mon.eeprom[BAN..BAN + 8].copy_from_slice(&torn);
    assert_eq!(boots(&mut mon, 1), [Runs('A')]);
    assert_eq!(mon.ban(), torn);
    let mut mon = with_codes(&stock, "crash", "healthy");
    mon.eeprom[BAN..BAN + 8].copy_from_slice(&torn);
    assert_eq!(boots(&mut mon, 3), [Dead('A'), Runs('B'), Runs('B')]);
}

/// The limit of the design, unchanged: once the trial has passed nothing counts a later fault, and no copy is set
/// aside. Exit still gives stock.
#[test]
#[ignore = "full boots; needs the dump"]
fn a_fault_after_the_trial_is_not_contained() {
    let stock = skip_unless!(stock());
    for name in ["late_crash", "late_hang"] {
        let mut mon = with_codes(&stock, name, "healthy");
        assert_eq!(boots(&mut mon, 5), [Dead('A'); 5], "{name}");
        assert_eq!(mon.ban(), BLANK, "{name}");
        let mut run = mon.power_on();
        run.set_key(0x02);
        assert!(run.passes(2));
        run.set_key(0);
        assert!(run.load_time() && run.trial_end() && run.passes(30) && run.answers_ddc(), "{name}");
        assert_eq!(run.phase(), PHASE_OFF);
    }
}

#[test]
#[ignore = "full boots; needs the dump"]
fn a_crash_late_in_the_trial_is_counted_and_the_copy_replaced() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "late_crash", "healthy");
    let mut run = mon.power_on();
    assert!(run.load_time());
    assert!(!run.passes(40), "call 20 faults, inside the 60 s");
    mon.power_off(&run);
    assert_eq!(boots(&mut mon, 2), [Runs('B'), Runs('B')]);
}

#[test]
#[ignore = "full boots; needs the dump"]
fn no_code_at_all_is_healthy_and_stays_so() {
    let stock = skip_unless!(stock());
    let mut mon = with_codes(&stock, "", "");
    assert_eq!(boots(&mut mon, 4), [NoCode; 4]);
    assert_eq!(mon.record()[4], 3);
}
