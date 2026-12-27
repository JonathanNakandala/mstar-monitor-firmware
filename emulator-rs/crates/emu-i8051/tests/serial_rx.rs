//! UART receive: queue, REN, RI, SM2, overrun hold, peer, interrupts, snapshot and determinism.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]
mod serial_common;

use emu_i8051::{Cpu8051, Port, RxByte, SerialConfig, TxRecord, UartPeer};
use serial_common::{image, run_to, serial_cpu};

const SCON_RI_LOOP: &[u8] = &[
    0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, // SCON mode 1 + REN; timer 1 at 96 instructions per bit
    0x30, 0x98, 0xFD, 0xE5, 0x99, 0xC2, 0x98, 0xFA, // JNB RI,$; MOV A,SBUF; CLR RI; MOV R2,A
    0x30, 0x98, 0xFD, 0xE5, 0x99, 0x80, 0xFE, // JNB RI,$; MOV A,SBUF; SJMP $
];

fn sfr(c: &Cpu8051, a: u8) -> u8 {
    c.sfr[usize::from(a - 0x80)]
}

#[test]
fn two_queued_bytes_arrive_one_frame_apart() {
    let mut c = serial_cpu(&[(0, SCON_RI_LOOP)]);
    c.run(1).unwrap(); // SCON = mode 1 + REN; the peer sends only after the receiver is on
    c.serial_push_rx(Port::Uart0, &[0x5A, 0xA5]);
    // REN is set by instruction 1; a frame is 10 bits of 96 instructions, RI in the middle of the stop bit.
    let end = run_to(&mut c, 0x16, 5000);
    assert_eq!((c.iram[2], sfr(&c, 0xE0)), (0x5A, 0xA5));
    assert_eq!(end, 1 + 2 * 912 + 1);
}

#[test]
fn bytes_wait_for_ren() {
    // REN stays clear for 256 DJNZ iterations, then SCON=50h
    let p = [
        0x75, 0x98, 0x40, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x78, 0x00, 0xD8, 0xFE, 0x75, 0x98, 0x50, 0x30, 0x98,
        0xFD, 0x80, 0xFE,
    ];
    let mut c = serial_cpu(&[(0, &p)]);
    run_to(&mut c, 0x0D, 2000);
    c.serial_push_rx(Port::Uart0, &[0x77]); // sent while REN is clear: lost, as on silicon
    // SCON written at instruction 4 + 256 + 1 = 261
    run_to(&mut c, 0x10, 2000);
    assert_eq!(sfr(&c, 0x98) & 1, 0);
    assert!(c.serial_state().unwrap().channels[0].rx.is_empty());
    c.serial_push_rx(Port::Uart0, &[0x88]); // sent after REN: received one frame later
    assert_eq!(run_to(&mut c, 0x13, 5000), 261 + 912);
    assert_eq!(c.serial_state().unwrap().channels[0].rx_reg, 0x88);
    c.run(3000).unwrap();
    assert_eq!(c.serial_state().unwrap().channels[0].rx_reg, 0x88, "the early byte never arrives");
}

#[test]
fn ri_set_holds_the_next_byte_without_losing_it() {
    let p = [0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x80, 0xFE];
    let mut c = serial_cpu(&[(0, &p)]);
    c.run(1).unwrap();
    c.serial_push_rx(Port::Uart0, &[1, 2, 3]);
    c.run(6000).unwrap();
    let s = c.serial_state().unwrap();
    assert_eq!((s.channels[0].rx_reg, s.channels[0].rx.len(), sfr(&c, 0x98) & 1), (1, 2, 1));
}

#[test]
fn sm2_drops_frames_without_the_ninth_bit() {
    let p = [0x75, 0x98, 0xB0, 0x30, 0x98, 0xFD, 0xE5, 0x99, 0x80, 0xFE]; // mode 2, SM2, REN
    let mut c = serial_cpu(&[(0, &p)]);
    c.run(1).unwrap(); // REN on first
    c.serial_push_rx_frame(Port::Uart0, RxByte { byte: 0x11, ninth: false, not_before: 0 });
    c.serial_push_rx_frame(Port::Uart0, RxByte { byte: 0x22, ninth: true, not_before: 0 });
    run_to(&mut c, 0x08, 5000);
    assert_eq!((sfr(&c, 0xE0), sfr(&c, 0x98) & 4), (0x22, 4));
}

struct Plus1;
impl UartPeer for Plus1 {
    fn on_tx(&mut self, rec: &TxRecord) -> Vec<u8> {
        vec![rec.byte.wrapping_add(1)]
    }
}

#[test]
fn a_peer_answers_after_the_frame() {
    let p = [
        0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x75, 0x99, 0x10, 0x30, 0x98, 0xFD, 0xE5, 0x99, 0x80,
        0xFE,
    ];
    let mut c = serial_cpu(&[(0, &p)]);
    c.serial_set_peer(Box::new(Plus1));
    let end = run_to(&mut c, 0x11, 5000);
    assert_eq!(sfr(&c, 0xE0), 0x11);
    // the answer's frame starts when the transmit frame ended (4 + 960) and RI comes 912 instructions later
    assert_eq!(end, 4 + 960 + 912 + 1);
}

fn irq_cpu(main: &[u8], vector: usize, isr: &[u8]) -> Cpu8051 {
    serial_cpu(&[(0, main), (vector, &[0x02, 0x00, 0x40]), (0x40, isr)])
}

#[test]
fn uart0_interrupt_on_ti() {
    let main = [0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x75, 0xA8, 0x90, 0x75, 0x99, 0x41, 0x80, 0xFE];
    let isr = [0x05, 0x30, 0xC2, 0x99, 0xC2, 0x98, 0x32]; // INC 30h; CLR TI; CLR RI; RETI
    let mut c = irq_cpu(&main, 0x23, &isr);
    c.run(3000).unwrap();
    assert_eq!((c.iram[0x30], c.in_service), (1, false));
}

#[test]
fn no_interrupt_without_es_and_the_flag_stays_up() {
    let main = [0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x75, 0xA8, 0x80, 0x75, 0x99, 0x41, 0x80, 0xFE];
    let mut c = irq_cpu(&main, 0x23, &[0x05, 0x30, 0x32]);
    c.run(3000).unwrap();
    assert_eq!((c.iram[0x30], sfr(&c, 0x98) & 2), (0, 2));
}

#[test]
fn uart1_interrupts_through_ien2() {
    // S1CON=90h, S1REL=0x3D9, IEN2.0, EA, then S1BUF; and one received byte
    let main = [
        0x75, 0x9B, 0x90, 0x75, 0xBB, 0x03, 0x75, 0x9D, 0xD9, 0x75, 0x9A, 0x01, 0x75, 0xA8, 0x80, 0x75, 0x9C, 0x41,
        0x80, 0xFE,
    ];
    let isr = [0x05, 0x31, 0x53, 0x9B, 0xFD, 0x53, 0x9B, 0xFE, 0x32]; // INC 31h; clear TI1, RI1; RETI
    let mut c = irq_cpu(&main, 0x83, &isr);
    c.run(1).unwrap(); // S1CON = 90h (REN1 set)
    c.serial_push_rx(Port::Uart1, &[0x99]);
    c.run(6000).unwrap();
    assert_eq!(c.iram[0x31], 2, "one entry for TI1 and one for RI1");
    assert!(c.serial_tx(Port::Uart0).is_empty());
}

#[test]
fn snapshot_restore_and_determinism() {
    let p = [0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x75, 0x99, 0x41, 0x80, 0xFE];
    let run = |n| {
        let mut c = serial_cpu(&[(0, &p)]);
        c.run(1).unwrap();
        c.serial_push_rx(Port::Uart0, &[9, 8]);
        c.run(n).unwrap();
        c
    };
    let mut a = run(400);
    let saved = a.serial_state().unwrap();
    assert_eq!(saved, run(400).serial_state().unwrap());
    a.run(3000).unwrap();
    assert_ne!(Some(saved.clone()), a.serial_state());
    a.serial_restore(saved.clone());
    assert_eq!(a.serial_state(), Some(saved.clone()));
    let mut fresh = Cpu8051::new(vec![image(&[(0, &p)])]);
    assert!(fresh.serial_state().is_none());
    fresh.serial_restore(saved);
    assert_eq!(fresh.serial_config(), Some(SerialConfig::default()));
}

#[test]
fn enabled_but_untouched_changes_nothing() {
    // timer 0 running with its interrupt, no serial register touched: snapshots match the plain core
    let main = [0x75, 0x89, 0x02, 0x75, 0x8C, 0x00, 0x75, 0xA8, 0x82, 0x75, 0x88, 0x10, 0x80, 0xFE];
    let parts = [(0usize, &main[..]), (0x0B, &[0x32][..])];
    let mut on = serial_cpu(&parts);
    let mut off = Cpu8051::new(vec![image(&parts)]);
    on.run(20_000).unwrap();
    off.run(20_000).unwrap();
    assert_eq!(on.snapshot(), off.snapshot());
}

const REN_LATE_COLLECT: &[u8] = &[
    0x75, 0x98, 0x40, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x78, 0x30, // SCON mode 1, no REN; timer 1; R0=30h
    0x75, 0x98, 0x50, // SCON = mode 1 + REN
    0x30, 0x98, 0xFD, 0xE5, 0x99, 0xC2, 0x98, 0xF6, 0x08, 0x80,
    0xF5, // JNB RI,$; MOV A,SBUF; CLR RI; MOV @R0,A; INC R0; loop
];

fn collect_after_ren(drop_rx_on_ren: bool) -> Vec<u8> {
    let mut c = Cpu8051::new(vec![image(&[(0, REN_LATE_COLLECT)])]);
    c.enable_serial(SerialConfig { drop_rx_on_ren, ..SerialConfig::default() });
    c.serial_push_rx(Port::Uart0, &[0xAA, 0xBB]); // arrives while REN is still 0 (host-side, before any run)
    run_to(&mut c, 0x0E, 2000);
    c.serial_push_rx(Port::Uart0, &[0x11, 0x22, 0x33, 0x44, 0x55]);
    c.run(9000).unwrap();
    c.iram[0x30..0x37].to_vec()
}

#[test]
fn drop_rx_on_ren_discards_bytes_that_arrived_before_ren() {
    assert_eq!(&collect_after_ren(true)[..5], &[0x11, 0x22, 0x33, 0x44, 0x55]);
    assert_eq!(collect_after_ren(true)[5], 0);
}

#[test]
fn without_drop_rx_on_ren_early_bytes_stay_queued() {
    assert_eq!(collect_after_ren(false), [0xAA, 0xBB, 0x11, 0x22, 0x33, 0x44, 0x55]);
}
