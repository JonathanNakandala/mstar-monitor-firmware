//! The summary: one made-up program per outcome (no vendor bytes), and what it says, advises and leaves out.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::many_single_char_names
)]

mod common;

use common::*;
use emu_discover::{
    Config, Limits, MainLoop, Model, Options, Overlay, Place, Report, Step, Stop, Summary, discover, next_poll_stop,
    summarize, summary_json, summary_text, text, to_json,
};
use emu_machine::{Board, embedded};

/// Where the made-up main program starts.
const APP: u32 = 0x400;
/// The routine its loop calls.
const F: u32 = 0x300;
/// A register of the closed list (the first of the mailbox bank).
const CLOSED: u32 = 0xa020_6600;

fn addi(rd: u32, ra: u32, imm: i32) -> u32 {
    0xFC00_0000 | rd << 21 | ra << 16 | (imm as u32 & 0xffff)
}

/// A known board with the made-up main program; `main_loop` is what its file names.
fn board(main_loop: Option<u32>) -> Board {
    let mut b = embedded("dell-up2718q").unwrap();
    (b.boot.app_entry, b.boot.app_entry_from_prefix, b.hooks.main_loop) = (Some(APP), None, main_loop);
    b
}

fn pass(img: &[u8], b: Board, steps: u64, poll_stop: u64) -> (Report, Limits) {
    let cfg = Config { steps, poll_stop };
    let opts = Options {
        cfg,
        use_board_table: false,
        borrow_from: Some(Vec::new()),
        skip_boards: Vec::new(),
        start_table: None,
    };
    let r = discover(img, b, &Overlay::default(), &opts).unwrap();
    (r, Limits { cfg, poll_stop_max: 4_000_000, added: 0 })
}

fn judge(img: &[u8], b: Board, steps: u64, poll_stop: u64) -> (Report, Summary, String) {
    let (r, l) = pass(img, b, steps, poll_stop);
    let s = summarize(&r, &l);
    let t = summary_text(&r, &s, None);
    (r, s, t)
}

/// Waits at 0x108 until bit 7 of the register is set.
fn wait_for(reg: u32) -> Vec<u8> {
    image(&[(
        START,
        vec![movhi(3, reg >> 16), ori(3, 3, reg & 0xffff), lbz(4, 3, 0), andi(4, 4, 0x80), sfeqi(4, 0), bf(-12), j(0)],
    )])
}

/// At `at`: a loop of three calls, `rounds` times (0: for ever), then a loop that does nothing.
fn three_calls(at: u32, rounds: u32) -> Vec<(u32, Vec<u32>)> {
    let head = at + 4;
    let mut w = vec![ori(5, 0, rounds)];
    w.extend([ori(6, 6, 0); 6]);
    for _ in 0..3 {
        let from = at + 4 * w.len() as u32;
        w.push(jal(F as i32 - from as i32));
    }
    if rounds > 0 {
        w.extend([addi(5, 5, -1), sfnei(5, 0)]);
        let from = at + 4 * w.len() as u32;
        w.extend([bf(head as i32 - from as i32), j(0)]);
    } else {
        let from = at + 4 * w.len() as u32;
        w.push(j(head as i32 - from as i32));
    }
    vec![(at, w), (F, vec![ori(6, 6, 0), ori(6, 6, 0)])]
}

fn with_return(mut words: Vec<(u32, Vec<u32>)>, start: Vec<u32>) -> Vec<u8> {
    if !start.is_empty() {
        words.push((START, start));
    }
    let mut img = image(&words);
    let at = F as usize + 8;
    img[at..at + 2].copy_from_slice(&JR_R9.to_be_bytes());
    img
}

fn into_app() -> Vec<u32> {
    vec![ori(6, 6, 0), j(APP as i32 - START as i32 - 4)]
}

#[test]
fn stopped_in_the_start_up_code_at_a_wait_whose_answer_the_code_shows() {
    let (r, s, t) = judge(&wait_for(REG), board(None), 5000, 50);
    assert_eq!(s.place, Place::StartUp);
    assert!(matches!(&s.stop, Stop::Waiting { address: REG, pc: 0x108, reads: 50, ended: true, tested: true, .. }));
    assert!(t.contains("the start-up code only") && t.contains("The main program was not reached."), "{t}");
    assert!(t.contains("the code at 0x108 waits for register 0xa0f00100 to change. Read 50 times."), "{t}");
    assert!(t.contains("Who else reads it: none of the boards consulted."), "{t}");
    // The answer is a proposal that needs no review: the same limits, no longer wait.
    assert!(matches!(s.step, Step::Again { steps: 5000, poll_stop: 50, longer: false, .. }), "{:?}", s.step);
    let doc = summary_json(&r, &s, Some("emu x"));
    assert_eq!((&doc["reached"], &doc["stop"]["kind"]), (&"start-up code".into(), &"waiting".into()));
    assert_eq!((&doc["stop"]["address"], &doc["next_command"]), (&"0xa0f00100".into(), &"emu x".into()));
}

#[test]
fn who_else_reads_it_comes_from_the_tables_of_the_known_boards() {
    let img = wait_for(0xa020_25c0);
    let cfg = Config { steps: 5000, poll_stop: 50 };
    let opts = Options { cfg, use_board_table: false, borrow_from: None, skip_boards: Vec::new(), start_table: None };
    let r = discover(&img, board(None), &Overlay::default(), &opts).unwrap();
    let s = summarize(&r, &Limits { cfg, poll_stop_max: 0, added: 0 });
    let Stop::Waiting { read_by, .. } = &s.stop else { panic!("{:?}", s.stop) };
    assert!(
        read_by.contains(&"dell-s718ql".to_owned()) && !read_by.contains(&"dell-up2718q".to_owned()),
        "{read_by:?}"
    );
}

#[test]
fn a_loop_in_the_start_up_code_is_not_called_a_main_loop() {
    let (r, s, t) = judge(&with_return(three_calls(START, 0), Vec::new()), board(None), 20_000, 1000);
    assert!(matches!(s.main_loop, MainLoop::NotFound { start_up: 1.., left: 0 }), "{:?}", s.main_loop);
    assert!(t.contains("Main loop: not found. The loops in the details are inside the start-up code."), "{t}");
    let details = text(&r);
    assert!(details.contains("loop in the start-up code, not a main loop: 0x104"), "{details}");
    assert!(!details.contains("candidate main_loop"), "{details}");
    let doc = to_json(&r);
    assert_eq!(
        (&doc["hook_candidates"][0]["hook"], &doc["hook_candidates"][0]["part"]),
        (&"main_loop".into(), &"start-up code".into())
    );
}

#[test]
fn a_loop_of_the_main_program_that_still_runs_is_offered_as_not_confirmed() {
    let img = with_return(three_calls(APP, 0), into_app());
    let (_, s, t) = judge(&img, board(None), 20_000, 1000);
    assert_eq!((s.place, &s.stop), (Place::Main, &Stop::Budget));
    assert!(matches!(s.main_loop, MainLoop::Likely(l) if l.head == APP + 4), "{:?}", s.main_loop);
    assert!(t.contains("the main program. It was entered at 0x400 after 2 instructions."), "{t}");
    assert!(t.contains("perhaps the loop at 0x404.") && t.contains("Not confirmed."), "{t}");
    assert!(matches!(s.step, Step::Person(w) if w.contains("hooks.main_loop")));
}

#[test]
fn a_loop_of_the_main_program_that_ended_is_not_the_main_loop() {
    let img = with_return(three_calls(APP, 600), into_app());
    let (_, s, t) = judge(&img, board(None), 20_000, 1000);
    assert!(matches!(s.main_loop, MainLoop::NotFound { start_up: 0, left: 1.. }), "{:?}", s.main_loop);
    assert!(t.contains("in the main program, but had ended before the run did"), "{t}");
    assert!(matches!(s.step, Step::Again { steps: 200_000, longer: true, .. }), "{:?}", s.step);
}

#[test]
fn the_main_loop_the_board_file_names_is_recognised_by_coming_back_to_it() {
    let img = with_return(three_calls(APP, 0), into_app());
    let (_, s, t) = judge(&img, board(Some(APP + 4)), 20_000, 1000);
    assert!(matches!(s.main_loop, MainLoop::Named { going: true, seen } if seen.rounds > 20), "{:?}", s.main_loop);
    assert!(t.contains("to 0x404, the address the board file names, and was still going round at the end"), "{t}");
    assert_eq!(s.step, Step::Run);
    // A draft's answers were never confirmed: no normal run is offered.
    let (mut r, l) = pass(&img, board(Some(APP + 4)), 20_000, 1000);
    r.facts.guessed = true;
    assert!(matches!(summarize(&r, &l).step, Step::Person(_)));
    // Named, but never executed.
    let (_, s, t) = judge(&img, board(Some(0x900)), 20_000, 1000);
    assert!(matches!(s.main_loop, MainLoop::NotFound { .. }));
    assert!(t.contains("not reached. The board file names 0x900; the run did not come there."), "{t}");
}

#[test]
fn a_program_that_cannot_go_on_says_where_and_offers_no_command() {
    // A read from an address where nothing is.
    let img = image(&[(START, vec![movhi(3, 0x5000), lwz(4, 3, 0), j(0)])]);
    let (_, s, t) = judge(&img, board(None), 5000, 50);
    assert!(matches!(&s.stop, Stop::Crash(e) if e.contains("0x50000000")), "{:?}", s.stop);
    assert!(t.contains("the program could not go on: no memory at 0x50000000"), "{t}");
    assert!(t.contains("Next: no command leads on from here. A person has to"), "{t}");
}

#[test]
fn a_wait_without_end_is_named_when_the_budget_ends_first_and_when_the_emulator_gives_up() {
    let (r, s, t) = judge(&wait_for(REG), board(None), 300_000, 1_000_000);
    // Shorter than the window the end is judged over: only the budget is known.
    assert_eq!((r.run.tail.state, &s.stop), (emu_discover::TailState::Short, &Stop::Budget), "{t}");
    // Reads and writes in turn: neither limit on reads applies.
    let img = image(&[(START, vec![movhi(3, REG >> 16), ori(3, 3, REG & 0xffff), lbz(4, 3, 0), sb(3, 0, 5), j(-8)])]);
    let (_, s, t) = judge(&img, board(None), 1_500_000, 100_000_000);
    assert!(matches!(s.stop, Stop::Waiting { address: REG, ended: false, .. }), "{:?}", s.stop);
    assert!(t.contains("went round in") && t.contains("It kept reading register 0xa0f00100"), "{t}");
    assert!(matches!(s.step, Step::Again { steps: 15_000_000, longer: true, .. }), "{:?}", s.step);
    let (_, s, t) = judge(&wait_for(REG), board(None), 2_000_000, 1_000_000);
    assert!(
        matches!(s.stop, Stop::Waiting { address: REG, pc: 0x108, reads: 100_001, ended: true, .. }),
        "{:?}",
        s.stop
    );
    assert!(t.contains("Read 100,001 times."), "{t}");
}

#[test]
fn a_loop_that_touches_no_register_is_told_from_a_long_copy_by_its_length() {
    let img = image(&[(START, vec![ori(6, 6, 0), j(0)])]);
    let mut b = board(None);
    b.interrupt.handler = None;
    let (mut r, l) = pass(&img, b, 1_500_000, 1000);
    let s = summarize(&r, &l);
    assert!(matches!(s.stop, Stop::Silent { .. }), "{:?}", s.stop);
    assert!(matches!(s.step, Step::Again { longer: true, .. }), "{:?}", s.step);
    r.run.icount = 200_000_000;
    let s = summarize(&r, &l);
    let t = summary_text(&r, &s, None);
    assert!(t.contains("For 200,000,000 instructions it touched no register"), "{t}");
    assert!(t.contains("sends no timer ticks"), "{t}");
    assert!(matches!(s.step, Step::Person(w) if w.contains("interrupt.handler")), "{:?}", s.step);
}

#[test]
fn a_closed_register_ends_the_run_on_purpose_and_nothing_about_it_is_offered() {
    let (r, s, t) = judge(&wait_for(CLOSED), board(None), 5000, 50);
    assert_eq!((&s.stop, &s.step), (&Stop::Closed { address: CLOSED }, &Step::Nothing));
    assert!(t.contains("closed registers. The run ends here on purpose."), "{t}");
    assert!(t.contains("Next: nothing.") && !t.contains("--"), "{t}");
    assert_eq!(next_poll_stop(&r, &Config { steps: 5000, poll_stop: 50 }, 4000), None, "it is not waited for longer");
    let p = &r.proposals[0];
    assert!(p.closed && p.model == Model::Latch && p.needs_review);
    assert!(!Overlay::default().add(p), "--apply leaves it out");
    let details = text(&r) + &to_json(&r).to_string();
    assert!(!details.contains("0x80") && !details.contains("satisfies") && !details.contains("stalled:"), "{details}");
    // The same program on an ordinary register does get an answer.
    let (open, ..) = judge(&wait_for(REG), board(None), 5000, 50);
    assert!(open.proposals[0].model == Model::Fixed(0x80) && Overlay::default().add(&open.proposals[0]));
}

#[test]
fn an_answer_of_another_board_is_offered_once_and_as_not_confirmed() {
    let (mut r, mut l) = pass(&wait_for(REG), board(None), 5000, 50);
    l.poll_stop_max = 50;
    let p = &mut r.proposals[0];
    (p.needs_review, p.source) = (true, "borrowed:other".to_owned());
    let s = summarize(&r, &l);
    assert_eq!(s.step, Step::Take { id: "P0001".into(), from: Some("other".into()) });
    assert!(summary_text(&r, &s, None).contains("borrowed from other. Not confirmed"));
    // Just added: the next run uses it. In use and still waiting: not offered again.
    assert!(matches!(summarize(&r, &Limits { added: 1, ..l }).step, Step::Again { longer: false, .. }));
    r.facts.answered.push(REG);
    assert!(matches!(summarize(&r, &l).step, Step::Person(_)));
}

#[test]
fn a_wait_with_no_answer_is_given_more_reads_until_the_limit_and_then_a_person() {
    let (mut r, l) = pass(&wait_for(REG), board(None), 5000, 50);
    r.proposals[0].model = Model::Latch;
    assert!(matches!(summarize(&r, &l).step, Step::Again { steps: 5000, poll_stop: 500, .. }));
    let end = Limits { poll_stop_max: 50, ..l };
    assert!(matches!(summarize(&r, &end).step, Step::Person(w) if w.contains("value that ends the wait")));
}

#[test]
fn an_unknown_start_or_a_file_of_another_monitor_is_said() {
    let mut b = board(None);
    b.boot.app_entry = None;
    let (_, s, t) = judge(&wait_for(REG), b, 5000, 50);
    assert_eq!(s.place, Place::Unknown);
    assert!(t.contains("does not say where the main program starts"), "{t}");
    assert!(t.starts_with("Careful: the file does not match the board file"), "{t}");
}
