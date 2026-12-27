//! The flash source guard of the BDMA engine. finding 1: request-supplied code in RAM could program the engine
//! to copy a flash range the policy never opens into DRAM, where `mem` reads it. Once the guard is armed (the session does
//! it with its first `write_mem`) a transfer reads zeros outside the allowed ranges, for copies and CRCs alike; a machine
//! that never arms it behaves as before (the stock boot copies flash by this engine).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::reservation::LOAD;
use emu_machine::{Machine, registers_path};

const BDMA: u32 = 0xA020_1200;
const SRC: u32 = 0x0030_0000;
const OPEN: u32 = 0x0040_0000;
const DST: u32 = 0x0060_0000;
const POLY: u32 = 0x04C1_1DB7;

fn movhi(rd: u32, imm: u32) -> u32 {
    0xC000_0001 | rd << 21 | (imm & 0xffff) << 5
}
fn ori(rd: u32, ra: u32, imm: u32) -> u32 {
    0xC800_0000 | rd << 21 | ra << 16 | (imm & 0xffff)
}
fn sw(ra: u32, off: i32, rb: u32) -> u32 {
    0xEC00_0000 | rb << 21 | ra << 16 | ((off as u32 >> 2) & 0x3fff) << 2
}

/// The guest program: a store of each `(register, value)` and a return (`bt.jr r9`).
fn program(stores: &[(u32, u32)]) -> Vec<u8> {
    let mut words = Vec::new();
    for &(reg, value) in stores {
        words.extend([movhi(3, reg >> 16), ori(3, 3, reg), movhi(4, value >> 16), ori(4, 4, value), sw(3, 0, 4)]);
    }
    let mut code: Vec<u8> = words.iter().flat_map(|w| w.to_be_bytes()).collect();
    code.extend([0x85, 0x29]);
    code
}

/// Engine registers of one transfer (each 32-bit quantity is two 16-bit halves at +0 and +4).
fn transfer(mode: u32, (source, destination, length): (u32, u32, u32), (poly, seed): (u32, u32)) -> Vec<(u32, u32)> {
    let pair = |at: u32, v: u32| [(BDMA + at, v & 0xffff), (BDMA + at + 4, v >> 16)];
    let mut v = vec![(BDMA + 8, mode)];
    for (at, x) in [(0x10, source), (0x18, destination), (0x20, length), (0x28, poly), (0x30, seed)] {
        v.extend(pair(at, x));
    }
    v.push((BDMA, 1));
    v
}

fn machine(armed: Option<Vec<(u32, u32)>>) -> Option<Machine> {
    registers_path()?;
    let mut flash = vec![0u8; 0x0100_0000];
    flash[SRC as usize..SRC as usize + 16].copy_from_slice(&[0xA5; 16]);
    flash[OPEN as usize..OPEN as usize + 16].copy_from_slice(&[0x5A; 16]);
    let mut m = Machine::from_flash(&flash).unwrap();
    m.map.control().set_xip(false);
    if let Some(ranges) = armed {
        m.guard_flash_dma(ranges);
    }
    Some(m)
}

fn run(m: &mut Machine, stores: &[(u32, u32)]) {
    m.write_memory(LOAD, &program(stores)).unwrap();
    m.call(LOAD, &[], &[], 10_000).unwrap();
}

#[test]
fn without_the_guard_guest_code_copies_any_flash_range() {
    let Some(mut m) = machine(None) else { return };
    run(&mut m, &transfer(0x4045, (SRC, DST, 16), (0, 0)));
    assert_eq!(m.read_memory(DST, 16).unwrap(), [0xA5; 16], "stock engine behaviour");
}

#[test]
fn with_the_guard_a_range_outside_the_list_reads_as_zeros() {
    let Some(mut m) = machine(Some(vec![(OPEN, OPEN + 0x100)])) else { return };
    assert!(m.flash_dma_guarded());
    m.write_memory(DST, &[0xEE; 32]).unwrap();
    run(&mut m, &transfer(0x4045, (SRC, DST, 16), (0, 0)));
    assert_eq!(m.read_memory(DST, 16).unwrap(), [0u8; 16], "not on the list: zeros");
    run(&mut m, &transfer(0x4045, (OPEN, DST + 0x100, 16), (0, 0)));
    assert_eq!(m.read_memory(DST + 0x100, 16).unwrap(), [0x5A; 16], "on the list: the real bytes");
    // A transfer that straddles the end of an allowed range keeps only the bytes inside it.
    run(&mut m, &transfer(0x4045, (OPEN + 0x100 - 8, DST + 0x200, 16), (0, 0)));
    let got = m.read_memory(DST + 0x200, 16).unwrap();
    assert_eq!(got, [0u8; 16], "the bytes there are zero in the image: nothing to tell apart");
    assert!(m.dma_log().iter().any(|e| e.0 == 0 && e.1 == SRC), "the zeroing is logged as a withheld transfer");
}

#[test]
fn a_straddling_copy_keeps_the_allowed_part() {
    let Some(mut m) = machine(Some(vec![(OPEN, OPEN + 8)])) else { return };
    run(&mut m, &transfer(0x4045, (OPEN, DST, 16), (0, 0)));
    let mut want = [0x5Au8; 16];
    want[8..].fill(0);
    assert_eq!(m.read_memory(DST, 16).unwrap(), want);
}

#[test]
fn the_crc_of_a_range_outside_the_list_is_the_crc_of_zeros() {
    let crc = |armed: Option<Vec<(u32, u32)>>| {
        let mut m = machine(armed).unwrap();
        run(&mut m, &transfer(0x0345, (SRC, 0, 16), (POLY, 0)));
        m.dma_log().iter().find(|e| e.0 == 2).map(|e| e.2).unwrap()
    };
    if registers_path().is_none() {
        return;
    }
    let open = crc(None);
    let guarded = crc(Some(vec![(OPEN, OPEN + 0x100)]));
    let zeros = crc(Some(vec![]));
    assert_ne!(open, guarded, "unguarded, the CRC covers the real bytes");
    assert_eq!(guarded, zeros, "guarded, it covers zeros: no 32 bits of the range leak");
}

#[test]
fn a_snapshot_restore_does_not_disarm_it() {
    let Some(mut m) = machine(None) else { return };
    let before = m.snapshot();
    m.guard_flash_dma(Vec::new());
    m.restore(&before).unwrap();
    assert!(m.flash_dma_guarded(), "the guard belongs to the session, not to the machine state");
    run(&mut m, &transfer(0x4045, (SRC, DST, 16), (0, 0)));
    assert_eq!(m.read_memory(DST, 16).unwrap(), [0u8; 16]);
}
