//! A tiny assembler for the synthetic programs of the tests (our own code, no vendor bytes): the 32-bit `bg.*` forms by
//! their bit patterns in `emu-aeon-decode`'s tables, checked against the decoder in `tests/asm.rs`.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::StrictTable;
use emu_discover::{Config, End, Run, run};
use emu_machine::Machine;

/// The flash size.
pub const FLASH: usize = 0x0100_0000;
/// Where the program is placed (the reset address).
pub const START: u32 = 0x100;
/// A register address no documented range claims.
pub const REG: u32 = 0xa0f0_0100;

pub fn movhi(rd: u32, imm: u32) -> u32 {
    0xC000_0001 | rd << 21 | (imm & 0xffff) << 5
}
pub fn ori(rd: u32, ra: u32, imm: u32) -> u32 {
    0xC800_0000 | rd << 21 | ra << 16 | (imm & 0xffff)
}
pub fn andi(rd: u32, ra: u32, imm: u32) -> u32 {
    0xC400_0000 | rd << 21 | ra << 16 | (imm & 0xffff)
}
pub fn lbz(rd: u32, ra: u32, off: i32) -> u32 {
    0xF000_0000 | rd << 21 | ra << 16 | (off as u32 & 0xffff)
}
pub fn lwz(rd: u32, ra: u32, off: i32) -> u32 {
    0xEC00_0002 | rd << 21 | ra << 16 | ((off as u32 >> 2) & 0x3fff) << 2
}
pub fn sb(ra: u32, off: i32, rb: u32) -> u32 {
    0xF800_0000 | rb << 21 | ra << 16 | (off as u32 & 0xffff)
}
pub fn sw(ra: u32, off: i32, rb: u32) -> u32 {
    0xEC00_0000 | rb << 21 | ra << 16 | ((off as u32 >> 2) & 0x3fff) << 2
}
pub fn sfeqi(ra: u32, imm: i32) -> u32 {
    0xC000_0000 | ra << 21 | (imm as u32 & 0xffff) << 5
}
pub fn sfnei(ra: u32, imm: i32) -> u32 {
    0xC000_0004 | ra << 21 | (imm as u32 & 0xffff) << 5
}
/// Branch if flag; `off` is the byte distance from the branch to the target.
pub fn bf(off: i32) -> u32 {
    0xD400_0003 | (off as u32 & 0x7f_ffff) << 3
}
pub fn bnf(off: i32) -> u32 {
    0xD400_0007 | (off as u32 & 0x7f_ffff) << 3
}
pub fn j(off: i32) -> u32 {
    0xE400_0001 | (off as u32 & 0x1ff_ffff) << 1
}
/// `bg.jal`.
pub fn jal(off: i32) -> u32 {
    0xE400_0000 | (off as u32 & 0x1ff_ffff) << 1
}
pub const JR_R9: u16 = 0x8529;

/// The flash image with the 32-bit words at `at`.
pub fn image(words: &[(u32, Vec<u32>)]) -> Vec<u8> {
    let mut img = vec![0u8; FLASH];
    for (at, ws) in words {
        for (i, w) in ws.iter().enumerate() {
            let o = *at as usize + 4 * i;
            img[o..o + 4].copy_from_slice(&w.to_be_bytes());
        }
    }
    img
}

/// `movhi r3,hi; ori r3,r3,lo` for the register address.
pub fn load_reg() -> Vec<u32> {
    vec![movhi(3, REG >> 16), ori(3, 3, REG & 0xffff)]
}

/// A learn-mode machine (Dell board, empty table) on the image, run for `steps` with the given poll stop.
pub fn go(img: &[u8], steps: u64, poll_stop: u64) -> Run {
    let table = StrictTable::load("").unwrap();
    let mut m = Machine::with_table(img, table.clone(), true).unwrap();
    run(&mut m, &table, Config { steps, poll_stop })
}

pub fn ended_by_budget(r: &Run) -> bool {
    r.end == End::Budget
}
