//! UART 1 byte time follows `S1REL` as it is rewritten at run time (the PM code reprograms the reload).
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]
mod serial_common;

use emu_i8051::{Port, SerialConfig};
use serial_common::serial_cpu;

/// `S1CON=90h`, `S1REL=0x3D9` (1248 clocks per bit), byte 41h, wait for `TI1`, `S1REL=0x3EC` (640 clocks per bit),
/// bytes 42h and 43h, then spin.
const TX_REWRITE: &[u8] = &[
    0x75, 0x9B, 0x90, 0x75, 0xBB, 0x03, 0x75, 0x9D, 0xD9, 0x75, 0x9C, 0x41, 0xE5, 0x9B, 0x30, 0xE1, 0xFB, 0x53, 0x9B,
    0xFD, 0x75, 0x9D, 0xEC, 0x75, 0x9C, 0x42, 0x75, 0x9C, 0x43, 0x80, 0xFE,
];

#[test]
fn tx_spacing_follows_the_reload_at_each_write() {
    let mut c = serial_cpu(&[(0, TX_REWRITE)]);
    c.run(3000).unwrap();
    let tx = c.serial_tx(Port::Uart1).to_vec();
    assert_eq!(tx.iter().map(|t| t.byte).collect::<Vec<_>>(), [0x41, 0x42, 0x43]);
    // byte 1 at the old rate: 10 bits of 1248 clocks = 1040 instructions
    assert_eq!(tx[1].start - tx[0].start, 1040);
    // bytes 2 and 3 at the new rate: 10 bits of 640 clocks = 534 instructions, TI after 9 bits = 480
    assert_eq!(tx[1].done - tx[1].start, 480);
    assert_eq!(tx[2].start - tx[1].start, 534);
    assert_eq!(tx[2].start_ns(&SerialConfig::default()) - tx[1].start_ns(&SerialConfig::default()), 534_000);
}

/// Receive loop for UART 1: set up, optionally rewrite `S1REL` after `N` DJNZ iterations, then wait for `RI1`
/// (ACC.0 of `S1CON`), clear it, repeat.
fn rx_program(new_low: u8) -> Vec<u8> {
    vec![
        0x75, 0x9B, 0x90, 0x75, 0xBB, 0x03, 0x75, 0x9D, 0xD9, 0x78, 200, 0xD8, 0xFE, 0x75, 0x9D, new_low, 0xE5, 0x9B,
        0x30, 0xE0, 0xFB, 0x53, 0x9B, 0xFE, 0x80, 0xF6,
    ]
}

fn arrivals(new_low: u8) -> (u64, u64) {
    let mut c = serial_cpu(&[(0, &rx_program(new_low))]);
    c.run(3).unwrap();
    c.serial_push_rx(Port::Uart1, &[0x11, 0x22]);
    let mut seen = Vec::new();
    while seen.len() < 2 {
        c.run(1).unwrap();
        if c.pc == 21 {
            seen.push(c.icount);
        }
        assert!(c.icount < 5000, "no second byte");
    }
    (seen[0], seen[1])
}

#[test]
fn rx_frame_in_flight_keeps_its_rate_and_the_next_byte_uses_the_new_one() {
    let (a0, a1) = arrivals(0xD9); // the same reload rewritten: nothing changes
    let (b0, b1) = arrivals(0xEC); // 640 clocks per bit from instruction ~214 on
    assert_eq!(a0, b0, "the frame already started ends when it would have");
    // 988 instructions per byte at the old rate, 507 at the new; the poll loop adds a few instructions of slack
    assert!((986..=996).contains(&(a1 - a0)), "{}", a1 - a0);
    assert!((505..=515).contains(&(b1 - b0)), "{}", b1 - b0);
}

#[test]
fn a_byte_sink_peer_captures_and_answers_nothing() {
    let mut c = serial_cpu(&[(0, TX_REWRITE)]);
    c.serial_set_peer(Box::new(emu_i8051::ByteSink));
    c.run(3000).unwrap();
    assert_eq!(c.serial_tx(Port::Uart1).len(), 3);
    let s = c.serial_state().unwrap();
    assert!(s.channels[1].rx.is_empty() && s.channels[0].rx.is_empty());
}
