//! The PM link on a SYNTHETIC PM program (no vendor bytes): the shared mailbox window, the lazy start at the first
//! doorbell, the frame the PM sends on UART 1, the front end's answer, unanswered frames, and snapshots. The PM program
//! is hand-assembled 8051 code at bank-0 address 0x10 that waits for the doorbell, sends one request frame on UART 1,
//! stores the 11 reply bytes in the data window, raises the ready byte and clears the doorbell.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::{Addr, Width};
use emu_devices::front_end::encode;
use emu_machine::{Board, Machine};
use serde_json::{Value, json};

const KTC: &str = include_str!("../../../data/boards/ktc-m27p20p.json");
const BANK0: usize = 0x10080;
/// Byte address of register index `idx` of bank 0x1033 (even: low byte of a pair, odd: high byte).
const fn reg(idx: u32) -> u32 {
    0xA000_0000 + 2 * (0x10_3300 + idx) - (idx & 1)
}

/// The PM program: UART 1 set up as the real PM does, wait for the doorbell, send `request`, read 11 bytes into 0x33D0...
fn program(request: &[u8]) -> Vec<u8> {
    let mut c: Vec<u8> = vec![0x75, 0x9B, 0x90, 0x75, 0xBB, 0x03, 0x75, 0x9D, 0xD9];
    let wait = 0x10 + c.len();
    c.extend([0x90, 0x33, 0xC0, 0xE0]);
    let jz = c.len();
    c.extend([0x60, 0x00]);
    for b in request {
        c.extend([0x75, 0x9C, *b, 0xE5, 0x9B, 0x30, 0xE1, 0xFB, 0x53, 0x9B, 0xFD]);
    }
    c.extend([0x7A, 0x0B, 0x90, 0x33, 0xD0]);
    let rx = c.len();
    c.extend([0xE5, 0x9B, 0x30, 0xE0, 0xFB, 0x53, 0x9B, 0xFE, 0xE5, 0x9C, 0xF0, 0xA3]);
    let back = (0x10 + rx).wrapping_sub(0x10 + c.len() + 2) as u8;
    c.extend([0xDA, back]);
    c.extend([0x90, 0x33, 0xC1, 0x74, 0x01, 0xF0, 0x90, 0x33, 0xC0, 0xE4, 0xF0]);
    c.extend([0x02, (wait >> 8) as u8, wait as u8]);
    let after_jz = 0x10 + jz + 2;
    // The JZ waits for the doorbell: back to `wait`, relative to the instruction after the JZ.
    c[jz + 1] = (wait as isize - after_jz as isize) as u8;
    c
}

fn board(extra: impl FnOnce(&mut Value)) -> Board {
    let mut v: Value = serde_json::from_str(KTC).unwrap();
    v["boot"]["app_entry_from_prefix"] = Value::Null;
    v["boot"]["app_entry"] = json!("0x2001c4");
    v["dma"]["withheld_partitions"] = json!([]);
    v["pm_peer"]["boot"]["stop_pc"]["value"] = json!("0x10");
    v["pm_peer"]["pm_image"]["masked"][0] = json!({"offset": "0x7000", "length": 16, "grade": "I", "evidence": "test"});
    v["pm_peer"]["front_end"]["ack_posted"] = json!([]); // the fixture answers the hello only (earlier work gave the real profile acknowledgements)
    extra(&mut v["pm_peer"]);
    // The KTC tick word is in flash (XIP) until the boot switches to DRAM; the uncached alias is writable at once.
    v["interrupt"]["tick_word"] = json!("0x80800000");
    Board::parse(&v.to_string()).unwrap()
}

fn image(code: &[u8]) -> Vec<u8> {
    let mut img = vec![0xFFu8; 16 << 20];
    img[BANK0..BANK0 + 3].copy_from_slice(&[0x02, 0x00, 0x10]);
    img[BANK0 + 0x10..BANK0 + 0x10 + code.len()].copy_from_slice(code);
    img
}

fn machine(request: &[u8]) -> Machine {
    let img = image(&program(request));
    // Attached by the builder: the profile has a `pm_peer` group that is on by default.
    Machine::from_board(&img, board(|_| {})).unwrap()
}

fn ap_write(m: &mut Machine, idx: u32, v: u8) {
    m.write_memory(reg(idx), &[v]).unwrap();
}

fn ap_read(m: &mut Machine, idx: u32) -> u8 {
    m.map.read(Addr::new(reg(idx)), Width::Byte).unwrap() as u8
}

/// The application's side of a hello: triple, doorbell; the next tick starts the PM's clock.
fn ring(m: &mut Machine, class: u8, cmd: u8) {
    for (i, v) in [(0xc2, class), (0xc3, cmd), (0xc4, 1), (0xc0, 1)] {
        ap_write(m, i, v);
    }
    m.tick().unwrap();
}

fn run_ap(m: &mut Machine, instructions: u64) {
    m.cpu.icount += instructions;
    m.tick().unwrap();
}

#[test]
fn the_pm_boots_when_attached_but_stands_still_until_the_doorbell() {
    let mut m = machine(&encode(0, 0x70, 0xff, 1, &[]));
    let s = m.pm_status().unwrap();
    assert!(!s.activated && s.error.is_none());
    let boot = s.pm_icount;
    assert_eq!(m.pm_core().unwrap().pc, 0x10);
    run_ap(&mut m, 1_000_000);
    assert_eq!(m.pm_status().unwrap().pm_icount, boot, "no doorbell, no PM time");
    assert_eq!(ap_read(&mut m, 0xc1), 0);
}

#[test]
fn a_skipped_delay_ms_gives_the_pm_its_time_at_once_and_only_after_the_doorbell() {
    let mut m = machine(&encode(0, 0x70, 0xff, 1, &[]));
    let delay = m.board().hooks.delay_ms.unwrap();
    let per_tick = m.board().interrupt.instructions_per_tick / 2;
    let boot = m.pm_status().unwrap().pm_icount;
    m.call(delay, &[1000], &[], 100).unwrap();
    assert_eq!(m.pm_status().unwrap().pm_icount, boot, "no doorbell, no PM time");
    ring(&mut m, 0x70, 0xff);
    let before = m.pm_status().unwrap().pm_icount;
    m.call(delay, &[500], &[], 100).unwrap();
    let ran = m.pm_status().unwrap().pm_icount - before;
    // No tick was needed, and the PM may end one instruction past its target.
    assert!(ran.abs_diff(500 * per_tick) <= 2, "{ran}");
    assert_eq!(ap_read(&mut m, 0xc1), 1, "the reply is there when the delay returns");
}

#[test]
fn the_hello_is_answered_through_the_shared_window_and_the_uart() {
    let hello = encode(0, 0x70, 0xff, 1, &[]);
    assert_eq!(hello, [0x00, 0x07, 0x00, 0x70, 0xff, 0x01, 0x89]);
    let mut m = machine(&hello);
    ring(&mut m, 0x70, 0xff);
    assert_eq!(ap_read(&mut m, 0xc0), 1, "the window holds what the application wrote");
    run_ap(&mut m, 2 * 5_000);
    assert_eq!(ap_read(&mut m, 0xc1), 0, "the frame is still on the wire");
    run_ap(&mut m, 2 * 400_000);
    let s = m.pm_status().unwrap();
    assert!(s.activated && s.error.is_none(), "{s:?}");
    assert_eq!((ap_read(&mut m, 0xc1), ap_read(&mut m, 0xc0)), (1, 0), "ready set, doorbell cleared by the PM");
    let reply: Vec<u8> = (0..11).map(|k| ap_read(&mut m, 0xd0 + k)).collect();
    assert_eq!(reply, encode(0, 0x70, 0xff, 1, &[0, 0, 0, 0x29]));
    let tx: Vec<u8> = m.pm_core().unwrap().serial_tx(emu_i8051::Port::Uart1).iter().map(|t| t.byte).collect();
    assert_eq!(tx, hello);
    let fe = m.pm_front_end().unwrap();
    assert_eq!((fe.borrow().frames().len(), fe.borrow().unanswered()), (1, 0));
}

#[test]
fn reply_time_comes_from_the_uart_not_from_the_wall() {
    let mut m = machine(&encode(0, 0x70, 0xff, 1, &[]));
    ring(&mut m, 0x70, 0xff);
    // 7 request bytes and 11 reply bytes at 1040 PM instructions each: nothing before the request is out.
    run_ap(&mut m, 2 * 6_000);
    assert_eq!(m.pm_core().unwrap().serial_tx(emu_i8051::Port::Uart1).len(), 6);
    run_ap(&mut m, 2 * 8_000);
    assert_eq!(ap_read(&mut m, 0xc1), 0, "the reply has not finished (11 frames of 1040 instructions)");
    run_ap(&mut m, 2 * 20_000);
    assert_eq!(ap_read(&mut m, 0xc1), 1);
}

#[test]
fn an_unknown_class_gets_no_reply_and_is_counted() {
    let mut m = machine(&encode(0, 0x20, 0x0c, 0, &[]));
    ring(&mut m, 0x20, 0x0c);
    run_ap(&mut m, 2 * 100_000);
    assert_eq!(ap_read(&mut m, 0xc1), 0, "the PM program is still waiting for a reply that never comes");
    let fe = m.pm_front_end().unwrap();
    assert_eq!(fe.borrow().unanswered(), 1);
    assert_eq!(fe.borrow().frames()[0].frame.class, 0x20);
}

#[test]
fn a_scripted_reply_makes_the_unknown_class_answerable() {
    let mut m = machine(&encode(0, 0x20, 0x0c, 0, &[]));
    m.pm_front_end().unwrap().borrow_mut().script(0x20, 0x0c, &[0xDE, 0xAD, 0xBE, 0xEF]);
    ring(&mut m, 0x20, 0x0c);
    run_ap(&mut m, 2 * 100_000);
    assert_eq!(ap_read(&mut m, 0xc1), 1);
    assert_eq!((0..4).map(|k| ap_read(&mut m, 0xd6 + k)).collect::<Vec<_>>(), [0xDE, 0xAD, 0xBE, 0xEF]);
}

#[test]
fn snapshot_restore_resumes_mid_exchange_and_the_footer_only_exists_with_a_link() {
    let hello = encode(0, 0x70, 0xff, 1, &[]);
    let img = image(&program(&hello));
    let plain = Machine::from_board(&img, board(|_| {}).without_pm_peer()).unwrap();
    let mut m = machine(&hello);
    let (without, with) = (plain.snapshot(), m.snapshot());
    assert!(!without.ends_with(b"EMPMLNK2") && with.ends_with(b"EMPMLNK2"));
    assert!(with.starts_with(&without[..8]));
    ring(&mut m, 0x70, 0xff);
    run_ap(&mut m, 2 * 9_000);
    let mid = m.snapshot();
    run_ap(&mut m, 2 * 100_000);
    let done: Vec<u8> = (0..11).map(|k| ap_read(&mut m, 0xd0 + k)).collect();
    assert_eq!(ap_read(&mut m, 0xc1), 1);
    // A second machine restored in the middle of the frame reaches the same reply at the same PM instruction count.
    let mut n = machine(&hello);
    n.restore(&mid).unwrap();
    assert_eq!(ap_read(&mut n, 0xc1), 0);
    n.cpu.icount = m.cpu.icount - 2 * 100_000;
    run_ap(&mut n, 2 * 100_000);
    assert_eq!((0..11).map(|k| ap_read(&mut n, 0xd0 + k)).collect::<Vec<_>>(), done);
    assert_eq!(n.pm_status().unwrap().pm_icount, m.pm_status().unwrap().pm_icount);
    // A snapshot with a link does not restore into a machine without one, and the other way round.
    let mut p = Machine::from_board(&img, board(|_| {}).without_pm_peer()).unwrap();
    assert!(p.restore(&with).is_err());
    assert!(n.restore(&without).is_err());
}

#[test]
fn a_board_without_a_peer_or_a_second_attach_is_an_error() {
    let img = image(&[]);
    let mut dell = Machine::from_board(&img, emu_machine::embedded("dell-up2718q").unwrap()).unwrap();
    assert!(dell.attach_pm_peer(&img).unwrap_err().to_string().contains("no $.pm_peer"));
    let mut m = machine(&encode(0, 0x70, 0xff, 1, &[]));
    assert!(m.attach_pm_peer(&img).unwrap_err().to_string().contains("already attached"));
}

#[test]
fn the_masked_range_is_not_read_and_a_short_image_is_refused() {
    let mut img = image(&program(&[]));
    // Bytes inside the masked range (0x7000..0x7010 of the bank) hold a marker; the PM must not see it.
    img[BANK0 + 0x7000..BANK0 + 0x7010].fill(0xA5);
    let m = Machine::from_board(&img, board(|_| {})).unwrap();
    let code = m.pm_core().unwrap().code();
    assert!((0x7000..0x7010).all(|a| code.byte(a) == 0xFF), "masked bytes read as the fill value");
    assert_eq!(code.byte(0x6fff), 0xFF);
    let mut short = Machine::from_board(&img, board(|_| {}).without_pm_peer()).unwrap();
    assert!(short.attach_pm_peer(&img[..BANK0 + 0x100]).is_err());
}

#[test]
fn the_builder_attaches_by_default_and_says_so() {
    let m = machine(&encode(0, 0x70, 0xff, 1, &[]));
    let note = m.pm_peer_note().unwrap();
    assert!(note.starts_with("pm peer: attached (PM bank 0 from the flash image at 0x10080+0xff80"), "{note}");
    assert!(note.contains("1 masked range(s) never read") && note.contains("bank 1 not read"), "{note}");
}

#[test]
fn the_opt_out_keeps_the_old_behaviour_and_is_visible() {
    let img = image(&program(&[]));
    let m = Machine::from_board(&img, board(|_| {}).without_pm_peer()).unwrap();
    assert!(m.pm_core().is_none() && m.pm_status().is_none());
    assert!(m.pm_peer_note().unwrap().contains("disabled"));
    // The profile switch does the same.
    let m = Machine::from_board(&img, board(|p| p["attach_by_default"] = json!(false))).unwrap();
    assert!(m.pm_core().is_none());
    // And an explicit attach still works on either.
    let mut m = m;
    m.attach_pm_peer(&img).unwrap();
    assert!(m.pm_core().is_some());
}

#[test]
fn an_image_without_a_usable_pm_is_a_notice_not_an_error() {
    let mut blank = vec![0xFFu8; 16 << 20];
    blank[BANK0..BANK0 + 2].copy_from_slice(&[0x80, 0xFE]); // SJMP $: the PM never reaches its main loop
    let m = Machine::from_board(&blank, board(|_| {})).unwrap();
    assert!(m.pm_core().is_none());
    let note = m.pm_peer_note().unwrap();
    assert!(note.starts_with("pm peer: not attached (") && note.contains("stub in use"), "{note}");
    let m = Machine::from_board(&blank[..2_000_000], board(|_| {})).unwrap();
    assert!(m.pm_peer_note().unwrap().starts_with("pm peer: not attached"));
    // A board with no group says nothing.
    let dell = Machine::from_board(&blank, emu_machine::embedded("dell-up2718q").unwrap()).unwrap();
    assert!(dell.pm_peer_note().is_none() && dell.pm_status().is_none());
}

#[test]
fn acknowledgements_come_from_the_profile_and_the_evidence_only_variant_drops_them() {
    let img = image(&program(&encode(0, 0x20, 0x0c, 0, &[])));
    let acked = |p: &mut Value| {
        p["front_end"]["ack_posted"] =
            json!([{"class": "0x20", "command": "0x0c", "grade": "I", "evidence": "test assumption"}]);
    };
    let mut m = Machine::from_board(&img, board(acked)).unwrap();
    ring(&mut m, 0x20, 0x0c);
    run_ap(&mut m, 2 * 100_000);
    assert!(m.pm_front_end().unwrap().borrow().frames()[0].answered, "the profile's acknowledgement is sent");
    let mut m = Machine::from_board(&img, board(acked).pm_peer_evidence_only()).unwrap();
    ring(&mut m, 0x20, 0x0c);
    run_ap(&mut m, 2 * 100_000);
    assert_eq!(m.pm_front_end().unwrap().borrow().unanswered(), 1);
}
