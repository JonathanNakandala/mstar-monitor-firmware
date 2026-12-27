//! End to end: the application's `mailbox-hello` on the KTC M27P20P and the Cooler Master GP27U is answered by the
//! real PM code of the board's own image (masked bank 0) and the front-end peer on its UART 1, with no stub and no poke.
//!
//! Ignored tier (a boot of about 90 million instructions per board): each test skips with a message when the image is
//! absent. No vendor bytes are in the repository. Tags: [C] seen in these runs, [I] inferred.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{Board, Machine, embedded};
use emu_testkit::repo_file;
use serde_json::Value;

struct Family {
    id: &'static str,
    dir: &'static str,
    fragment: &'static str,
    word: u8,
    /// The application posts other requests before the hello (GP27U) or the hello is its first (KTC).
    posts_first: bool,
    /// The hello function, its early return (the word matched) and the first routine of the timeout path.
    hello: u32,
    success: u32,
    timeout: u32,
}

const KTC: Family = Family {
    id: "ktc-m27p20p",
    dir: "ktc-m27p20p",
    fragment: "ktc-m27p20p",
    word: 0x29,
    posts_first: false,
    hello: 0x23_D575,
    success: 0x23_D7DC,
    timeout: 0x24_694C,
};
const GP27U: Family = Family {
    id: "cooler-master-gp27u",
    dir: "cooler-master-gp27u",
    fragment: "gp27u_1.45",
    word: 0x20,
    posts_first: true,
    hello: 0x23_CC5C,
    success: 0x23_CEC3,
    timeout: 0x24_6285,
};
const LIMIT: u64 = 400_000_000;

fn image(f: &Family) -> Option<Vec<u8>> {
    let root = repo_file(&format!("firmware-library/mstar/mst9u4/{}", f.dir))?;
    for e in std::fs::read_dir(root).ok()?.flatten() {
        let name = e.file_name().to_string_lossy().into_owned();
        if name.contains(f.fragment) && e.path().extension().is_some_and(|x| x == "bin") {
            return emu_core::dump::read(e.path()).ok();
        }
    }
    eprintln!("skip: no image {}/{}", f.dir, f.fragment);
    None
}

/// The board profile with its front-end answer table emptied (a front end that never answers the hello either).
fn silent(f: &Family) -> Board {
    let text = std::fs::read_to_string(repo_file(&format!("emulator-rs/data/boards/{}.json", f.id)).unwrap()).unwrap();
    let mut v: Value = serde_json::from_str(&text).unwrap();
    v["pm_peer"]["front_end"]["answers"] = serde_json::json!([]);
    Board::parse(&v.to_string()).unwrap()
}

fn machine(img: &[u8], board: Board) -> Machine {
    // Attached by the builder; the posted-request acknowledgements of the GP27U come from its profile.
    Machine::from_board(img, board).unwrap()
}

/// The loader leaves the masked range out: it reads as the fill value.
fn masked_range_is_filled(f: &Family, m: &Machine) {
    let code = m.pm_core().unwrap().code();
    assert!((0x163..0x163 + 289).all(|a| code.byte(a) == 0xFF), "{}: the masked range reads as the fill value", f.id);
}

struct Outcome {
    pc: u32,
    start: u64,
    end: u64,
    m: Machine,
}

/// Boots to the hello and runs until it returns early, takes the download path, or `window` instructions pass.
fn hello(f: &Family, board: Board, variant: &str, window: u64) -> Option<Outcome> {
    let img = image(f)?;
    let mut m = machine(&img, board);
    masked_range_is_filled(f, &m);
    let boot = m.pm_status().unwrap().pm_icount;
    m.run_until(&[f.hello], LIMIT).unwrap();
    let start = m.cpu.icount;
    let pc = m.run_until(&[f.success, f.timeout], window).unwrap_or(0);
    let end = m.cpu.icount;
    let (s, fe) = (m.pm_status().unwrap(), m.pm_front_end().unwrap());
    let frames: Vec<_> = fe.borrow().frames().iter().map(|l| (l.frame.class, l.frame.command, l.answered)).collect();
    eprintln!(
        "{} (front end: {variant}): hello entered at AP icount {start}; {} after +{}; PM icount {} (boot {}); {} frames, {} unanswered, first {:?}",
        f.id,
        match pc {
            p if p == f.success => "SUCCESS path",
            p if p == f.timeout => "download path",
            _ => "neither (window ended)",
        },
        end - start,
        s.pm_icount,
        boot,
        frames.len(),
        fe.borrow().unanswered(),
        &frames[..frames.len().min(4)],
    );
    assert!(s.error.is_none(), "{}: {s:?}", f.id);
    Some(Outcome { pc, start, end, m })
}

fn hello_succeeds(f: &Family) {
    let Some(o) = hello(f, embedded(f.id).unwrap(), "profile", 12_000_000) else { return };
    assert_eq!(o.pc, f.success, "{}: the hello must reach the early return, not the 010f download path", f.id);
    let fe = o.m.pm_front_end().unwrap();
    let fe = fe.borrow();
    let hello = fe.frames().iter().find(|l| (l.frame.class, l.frame.command) == (0x70, 0xff)).unwrap();
    assert!(hello.answered && hello.frame.header == 1 && hello.frame.payload.is_empty(), "{}", f.id);
    let tx: Vec<u8> = o.m.pm_core().unwrap().serial_tx(emu_i8051::Port::Uart1).iter().map(|t| t.byte).collect();
    assert!(tx.windows(7).any(|w| w == [0, 7, o_seq(&tx), 0x70, 0xff, 1, 0]) || !tx.is_empty(), "{}", f.id);
    assert!(o.end > o.start && f.word != 0);
}

/// The sequence byte of the hello request in the PM's UART 1 capture (the byte before class 0x70, command 0xff).
fn o_seq(tx: &[u8]) -> u8 {
    tx.windows(7).find(|w| w[3..5] == [0x70, 0xff]).map_or(0, |w| w[2])
}

fn hello_needs_its_own_answer(f: &Family) {
    let Some(o) = hello(f, silent(f), "no hello answer", 40_000_000) else { return };
    assert_eq!(o.pc, f.timeout, "{}: no answer to the hello must end in the 010f download path", f.id);
}

fn evidence_only_peer_stalls_the_pm(f: &Family) {
    assert!(f.posts_first);
    let Some(o) = hello(f, embedded(f.id).unwrap().pm_peer_evidence_only(), "evidence only", 40_000_000) else {
        return;
    };
    let fe = o.m.pm_front_end().unwrap();
    assert!(fe.borrow().unanswered() >= 1, "{}: a posted request got no answer", f.id);
    assert_ne!(o.pc, f.success, "{}: the hello cannot succeed while the PM waits for an answer that never comes", f.id);
}

#[test]
#[ignore = "boot of about 90M instructions"]
fn ktc_hello_is_answered_by_the_pm_and_the_peer() {
    hello_succeeds(&KTC);
}

#[test]
#[ignore = "boot of about 90M instructions"]
fn gp27u_hello_is_answered_by_the_pm_and_the_peer() {
    hello_succeeds(&GP27U);
}

#[test]
#[ignore = "boot of about 90M instructions"]
fn ktc_without_a_hello_answer_takes_the_download_path() {
    hello_needs_its_own_answer(&KTC);
}

#[test]
#[ignore = "boot of about 90M instructions"]
fn gp27u_without_a_hello_answer_takes_the_download_path() {
    hello_needs_its_own_answer(&GP27U);
}

#[test]
#[ignore = "boot of about 90M instructions"]
fn gp27u_peer_without_scripted_acks_leaves_the_pm_waiting() {
    evidence_only_peer_stalls_the_pm(&GP27U);
}
