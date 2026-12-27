//! A made-up firmware with a dispatcher, its table, a timer function and a clock, encoded here instruction by
//! instruction, and programs that only look like it.
#![allow(missing_docs)]

mod made_up;

use made_up::{Asm, BASE, CLOCK, DISPATCHER, SAVER, SLOT, START_UP, TIMER, Variant, entries, program};
use mstar_codescan::{Candidate, Interrupts, Role, StartUp, find_interrupts, scan};

fn find(app: &[u8], start_up: &[u8]) -> Interrupts {
    let s = scan(app, BASE, &[]);
    find_interrupts(app, BASE, &[], &s, StartUp { code: start_up, base: START_UP })
}

fn address(at: usize) -> u32 {
    BASE + at as u32
}

fn summary(found: &Interrupts) -> Vec<(u32, Role, bool, Option<u32>)> {
    found.candidates.iter().map(|c| (c.address, c.role, c.likely, c.tick_word)).collect()
}

fn likely(found: &Interrupts) -> Vec<&Candidate> {
    found.candidates.iter().filter(|c| c.likely).collect()
}

fn whole(sure: bool) -> Vec<(u32, Role, bool, Option<u32>)> {
    vec![
        (address(DISPATCHER), Role::Entry, sure, Some(CLOCK)),
        (address(TIMER), Role::TimerFunction, sure, Some(CLOCK)),
    ]
}

#[test]
fn the_dispatcher_the_timer_function_and_the_clock_are_found_from_the_exception_entries() {
    let found = find(&program(Variant::default()), &entries(DISPATCHER));
    assert_eq!(summary(&found), whole(true));
    let why = found.candidates[0].evidence.join("\n");
    assert!(why.contains("exception (5)") && why.contains("0x4802") && why.contains("0x310000"), "{why}");
}

#[test]
fn without_exception_entries_the_dispatcher_is_found_by_what_it_does() {
    assert_eq!(summary(&find(&program(Variant::default()), &[0; 0x1000])), whole(true));
    // Nothing then says that it serves the timer.
    let no_rearm = Variant { no_rearm: true, ..Variant::default() };
    assert_eq!(summary(&find(&program(no_rearm), &[0; 0x1000])), whole(false));
    assert_eq!(summary(&find(&program(no_rearm), &entries(DISPATCHER))), whole(true));
}

#[test]
fn a_function_that_saves_many_registers_is_not_a_handler() {
    let app = program(Variant::default());
    let found = find(&app, &[0; 0x1000]);
    assert!(found.candidates.iter().all(|c| c.address != address(SAVER)));
    // Even where an entry leads to it: nothing about it is likely, and no word is named.
    let found = find(&app, &entries(SAVER));
    assert_eq!(summary(&found), vec![(address(SAVER), Role::Entry, false, None)]);
}

#[test]
fn an_entry_that_saves_nothing_is_not_followed() {
    let mut a = Asm::default();
    a.at(0x500);
    a.jump(START_UP, address(SAVER), false);
    a.at(0x1000);
    assert_eq!(summary(&find(&program(Variant::default()), &a.0)), whole(true));
}

#[test]
fn a_word_that_is_counted_elsewhere_too_is_not_likely() {
    let found = find(&program(Variant { counted_elsewhere: true, ..Variant::default() }), &entries(DISPATCHER));
    assert!(likely(&found).is_empty(), "{:?}", summary(&found));
    assert!(found.candidates[0].evidence.iter().any(|e| e.contains("also change it")));
}

#[test]
fn a_word_that_nobody_reads_or_that_is_not_counted_every_time_is_not_the_clock() {
    for v in [Variant { never_read: true, ..Variant::default() }, Variant { conditional: true, ..Variant::default() }] {
        let found = find(&program(v), &entries(DISPATCHER));
        assert_eq!(summary(&found), vec![(address(DISPATCHER), Role::Entry, false, None)]);
    }
}

#[test]
fn two_functions_for_the_timer_are_reported_and_not_chosen() {
    let found = find(&program(Variant { two_timers: true, ..Variant::default() }), &entries(DISPATCHER));
    assert!(likely(&found).is_empty(), "{:?}", summary(&found));
    assert!(found.candidates.len() >= 3 && found.candidates[0].tick_word.is_none());
    assert!(found.notes.iter().any(|n| n.contains("equally good")), "{:?}", found.notes);
}

#[test]
fn a_function_for_another_source_is_not_the_timers() {
    let found = find(&program(Variant { other_source: true, ..Variant::default() }), &entries(DISPATCHER));
    assert_eq!(summary(&found), vec![(address(DISPATCHER), Role::Entry, false, None)]);
}

#[test]
fn a_program_without_any_of_it_gives_nothing() {
    let mut a = Asm::default();
    a.frame(-8);
    a.leave();
    let found = find(&a.0, &[0; 0x1000]);
    assert!(found.candidates.is_empty());
    assert!(!found.notes.is_empty());
}

#[test]
fn closed_code_is_not_read() {
    let app = program(Variant::default());
    let closed = [(TIMER, TIMER + 0x40)];
    let s = scan(&app, BASE, &closed);
    let found = find_interrupts(&app, BASE, &closed, &s, StartUp { code: &entries(DISPATCHER), base: START_UP });
    assert_eq!(summary(&found), vec![(address(DISPATCHER), Role::Entry, false, None)]);
}

#[test]
fn a_timer_function_that_the_exception_calls_itself_is_found() {
    let found = find(&program(Variant::default()), &entries(TIMER));
    assert_eq!(summary(&found), vec![(address(TIMER), Role::Entry, true, Some(CLOCK))]);
}

#[test]
fn a_routine_that_the_program_installs_is_followed() {
    let mut a = Asm::default();
    a.at(0x500);
    for r in 2..32 {
        a.save(r);
    }
    a.constant(7, SLOT);
    a.lwz(7, 7, 0);
    a.short(0x8408 | 7 << 5); // bt.jalr r7
    a.at(0x1000);
    let found = find(&program(Variant { installed: true, ..Variant::default() }), &a.0);
    assert_eq!(summary(&found), whole(true));
    assert!(found.candidates[0].evidence[0].contains("exception (5)"));
}

#[test]
fn setting_the_clock_to_zero_does_not_speak_against_it() {
    let found = find(&program(Variant { cleared: true, ..Variant::default() }), &entries(DISPATCHER));
    assert_eq!(summary(&found), whole(true));
}

#[test]
fn of_two_dispatchers_without_an_exception_entry_neither_is_likely() {
    let found = find(&program(Variant { two_dispatchers: true, ..Variant::default() }), &[0; 0x1000]);
    assert!(likely(&found).is_empty(), "{:?}", summary(&found));
    assert!(found.notes.iter().any(|n| n.contains("2 functions look like a dispatcher")), "{:?}", found.notes);
}

#[test]
fn a_routine_that_calls_through_a_table_without_asking_for_the_source_is_not_a_dispatcher() {
    let v = Variant { no_status: true, ..Variant::default() };
    assert_eq!(
        summary(&find(&program(v), &entries(DISPATCHER))),
        vec![(address(DISPATCHER), Role::Entry, false, None)]
    );
    assert!(find(&program(v), &[0; 0x1000]).candidates.is_empty());
}
