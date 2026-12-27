//! UART transmit timing, TI, baud sources and capture (opt-in serial model).
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]
mod serial_common;

use emu_i8051::{Cpu8051, Port, SerialConfig};
use serial_common::{first_tx, image, run_to, serial_cpu};

/// MOV SCON,#50h; MOV TMOD,#20h; MOV TH1,#FDh; MOV A,#41h; MOV SBUF,A; JNB TI,$; CLR TI; SJMP $
const MODE1_T1: &[u8] = &[
    0x75, 0x98, 0x50, 0x75, 0x89, 0x20, 0x75, 0x8D, 0xFD, 0x74, 0x41, 0xF5, 0x99, 0x30, 0x99, 0xFD, 0xC2, 0x99, 0x80,
    0xFE,
];

#[test]
fn mode1_timer1_ti_arrives_after_nine_bit_times() {
    let mut c = serial_cpu(&[(0, MODE1_T1)]);
    run_to(&mut c, 0x12, 5000);
    let r = first_tx(&c, Port::Uart0);
    // five instructions before the write; 12*32*3 = 1152 clocks per bit = 96 instructions; TI at the stop bit.
    assert_eq!((r.byte, r.start, r.done), (0x41, 5, 5 + 9 * 96));
    // the poll loop is one instruction long, so it exits on the instruction that sees TI, then CLR TI
    assert_eq!(c.icount, r.done + 1);
}

#[test]
fn smod_doubles_the_timer1_baud() {
    let mut p = MODE1_T1.to_vec();
    p.splice(9..9, [0x43, 0x87, 0x80]); // ORL PCON,#80h
    let mut c = serial_cpu(&[(0, &p)]);
    run_to(&mut c, 0x15, 5000);
    let r = first_tx(&c, Port::Uart0);
    assert_eq!(r.done - r.start, 9 * 48);
}

#[test]
fn internal_generator_uses_the_s0_reload() {
    // ORL ADCON0,#80h; MOV S0RELH,#03h; MOV S0RELL,#D9h; SCON=50h; SBUF write
    let p = [0x43, 0xD8, 0x80, 0x75, 0xBA, 0x03, 0x75, 0xAA, 0xD9, 0x75, 0x98, 0x50, 0x75, 0x99, 0x55];
    let mut c = serial_cpu(&[(0, &p)]);
    c.run(5).unwrap();
    let r = first_tx(&c, Port::Uart0);
    // 64 * (1024 - 0x3D9) = 2496 clocks per bit = 208 instructions; TI after 9 bit times
    assert_eq!(r.done - r.start, 9 * 208);
    assert_eq!(r.start, 5);
}

#[test]
fn mode0_and_mode2_frames() {
    // mode 0: eight bits of 12 clocks: eight instructions; mode 2: 11 bits of 64 clocks, TI after 10
    let m0 = [0x75, 0x98, 0x00, 0x75, 0x99, 0x11];
    let mut c = serial_cpu(&[(0, &m0)]);
    c.run(2).unwrap();
    let r = first_tx(&c, Port::Uart0);
    assert_eq!(r.done - r.start, 8);
    let m2 = [0x75, 0x98, 0x80, 0x75, 0x99, 0x11];
    let mut c = serial_cpu(&[(0, &m2)]);
    c.run(2).unwrap();
    let r = first_tx(&c, Port::Uart0);
    assert_eq!(r.done - r.start, (10u64 * 64).div_ceil(12));
}

#[test]
fn mode3_records_tb8() {
    let p = [0x75, 0x98, 0xC8, 0x75, 0x99, 0x22]; // SCON = mode 3, TB8
    let mut c = serial_cpu(&[(0, &p)]);
    c.run(2).unwrap();
    assert!(first_tx(&c, Port::Uart0).ninth);
}

#[test]
fn uart1_9600_baud_at_12_mhz() {
    // S1CON=90h (mode B, REN1), S1REL = 0x3D9 (the PM firmware's setting), two back-to-back S1BUF writes
    let p = [0x75, 0x9B, 0x90, 0x75, 0xBB, 0x03, 0x75, 0x9D, 0xD9, 0x75, 0x9C, 0x41, 0x75, 0x9C, 0x42];
    let mut c = serial_cpu(&[(0, &p)]);
    c.run(5).unwrap();
    let tx = c.serial_tx(Port::Uart1).to_vec();
    // 32 * 39 = 1248 clocks per bit; ten bits = 1040 instructions = 1.04 ms at 12 MHz (9615 baud)
    assert_eq!(tx[1].start - tx[0].start, 1040);
    assert_eq!(tx[0].done - tx[0].start, 936);
    assert_eq!(tx[0].start_ns(&SerialConfig::default()), 4_000);
    assert!(c.serial_tx(Port::Uart0).is_empty());
}

#[test]
fn a_second_write_queues_behind_the_first_frame() {
    let p = [0x75, 0x98, 0x00, 0x75, 0x99, 0x01, 0x75, 0x99, 0x02];
    let mut c = serial_cpu(&[(0, &p)]);
    c.run(3).unwrap();
    let tx = c.serial_tx(Port::Uart0);
    assert_eq!((tx[0].start, tx[1].start), (2, 2 + 8));
}

#[test]
fn take_tx_drains_the_capture() {
    let mut c = serial_cpu(&[(0, MODE1_T1)]);
    run_to(&mut c, 0x12, 5000);
    assert_eq!(c.serial_take_tx(Port::Uart0).len(), 1);
    assert!(c.serial_tx(Port::Uart0).is_empty());
}

#[test]
fn off_by_default_the_registers_are_latches() {
    let mut c = Cpu8051::new(vec![image(&[(0, MODE1_T1)])]);
    c.run(200).unwrap();
    assert_eq!(c.pc, 0x0D, "TI never rises without the model");
    assert!(c.serial_state().is_none() && c.serial_tx(Port::Uart0).is_empty());
}

#[test]
fn clock_ratio_scales_time() {
    let mut c = Cpu8051::new(vec![image(&[(0, MODE1_T1)])]);
    c.enable_serial(SerialConfig {
        osc_hz: 11_059_200,
        clocks_per_instruction: 6,
        uart1: false,
        ..SerialConfig::default()
    });
    run_to(&mut c, 0x12, 5000);
    let r = first_tx(&c, Port::Uart0);
    assert_eq!(r.done - r.start, 9 * 192);
}
