//! The live build of the Custom menu (`menu_live.bin`): data of format 2, its messages, and what stock's HDR loader writes.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use crate::custom_menu_message_support::*;
use crate::custom_menu_source::*;
use crate::custom_menu_support::*;

mod registers;
pub use registers::*;

pub const COPIES: [u32; 2] = [0x00A3_0000, 0x00A4_0000];
/// Offsets into a block (store.c, format2.py).
pub const LENGTH: usize = 3696;
const CRC: usize = 12;
const SEQUENCE: usize = 16;
const START_MODE: usize = 20;
const ENTRIES: usize = 64;
const ENTRY_BYTES: usize = 1124;
const MATRIX: usize = 8;
const TABLE: usize = 28;
const CURVE_FLAGS: usize = 988;
/// Status bytes and commands (`live_proto.c`).
pub const SOURCE_NONE: u8 = 0;
pub const COPY_A_USED: u8 = 1;
pub const COPY_B_USED: u8 = 2;
pub const LIVE: u8 = 3;
pub const DEFAULTS: u8 = 0;
pub const ACTIVE_DATA: u8 = 1;
pub const DROP: u8 = 4;
pub const TO_STOCK: u8 = 5;
pub const STAGES: u8 = 6;
/// In the status byte: saturation and hue are as after a power-on.
pub const NEUTRAL: u8 = 16;
/// Byte offsets into the live build's `struct dl` (`live_dl.h`).
pub const LAST_COMMAND_AT: u32 = 16;

pub fn live_build() -> Option<Monitor> {
    use_build("menu_live");
    good("fixes")
}

/// With data in the two flash copies.
pub fn stored(blocks: &[(u32, &[u8])]) -> Option<Monitor> {
    let mut monitor = live_build()?;
    for (at, block) in blocks {
        monitor.image.put(*at, block).unwrap();
    }
    Some(monitor)
}

/// A block of the defaults: what `store_begin(0)` makes.
pub fn defaults() -> Vec<u8> {
    let mut b = vec![0_u8; LENGTH];
    b[..12].copy_from_slice(&[b'H', b'D', b'R', b'2', 2, 0, 64, 0, 0x70, 0x0E, 0, 0]);
    for entry in 0..2 {
        b[ENTRIES + entry * ENTRY_BYTES + 2] = 75;
    }
    seal(b)
}

pub fn seal(mut b: Vec<u8>) -> Vec<u8> {
    let crc = crc32(&b[SEQUENCE..]);
    b[CRC..CRC + 4].copy_from_slice(&crc.to_le_bytes());
    b
}

pub fn crc_of(b: &[u8]) -> u32 {
    u32::from_le_bytes(b[CRC..CRC + 4].try_into().unwrap())
}

pub fn numbered(mut b: Vec<u8>, sequence: u32) -> Vec<u8> {
    b[SEQUENCE..SEQUENCE + 4].copy_from_slice(&sequence.to_le_bytes());
    seal(b)
}

pub fn starting_in(mut b: Vec<u8>, mode: u8) -> Vec<u8> {
    b[START_MODE] = mode;
    seal(b)
}

/// `b` with a matrix, a final table and (Reference) a curve of their own for `mode`, told apart by `n`.
pub fn shaped(mut b: Vec<u8>, mode: u8, n: u8) -> Vec<u8> {
    let at = ENTRIES + usize::from(mode - 2) * ENTRY_BYTES;
    b[at] = 3; // matrix and table
    let gain = i16::from(n);
    for (i, v) in [900 + gain, 60, 20, 30, 940 - gain, 10, 5, 40, 960].into_iter().enumerate() {
        b[at + MATRIX + 2 * i..at + MATRIX + 2 * i + 2].copy_from_slice(&i16::to_le_bytes(v));
    }
    for (i, byte) in b[at + TABLE..at + TABLE + 960].iter_mut().enumerate() {
        // Packed groups: a low-bits byte, then one step of `n` a point.
        *byte = if i % 320 % 5 == 0 || i % 320 > 309 { 0 } else { n & 15 };
    }
    if mode < 4 {
        let curve = at + CURVE_FLAGS;
        b[curve] = 1;
        for i in 0..65_u16 {
            let v = i * (1000 - u16::from(n));
            b[curve + 4 + 2 * usize::from(i)..curve + 6 + 2 * usize::from(i)].copy_from_slice(&v.to_le_bytes());
        }
    }
    seal(b)
}

/// An HDR10 source, the master on, `mode` chosen, and the receiver armed.
pub fn armed_in(monitor: &Monitor, mode: u8) -> Keys {
    let mut k = custom_with(monitor, HDR10, &[]);
    mode_to(&mut k, mode);
    arm(&mut k);
    k
}

/// To the Custom menu's home screen, from there, from one of its sub screens or from no menu.
pub fn home(k: &mut Keys) {
    if !((row(0)..row(16)).contains(&k.focus()) && k.word_at(symbol("screen")) == 0) {
        for _ in 0..8 {
            if k.focus() != 0xFFFF {
                k.tap("back", 1);
                k.go("wait 500");
            }
        }
        k.go("wait 8000");
        k.tap("ok", 2);
        enter(k);
    }
    assert_eq!(k.word_at(symbol("screen")), 0, "home screen");
}

/// Chooses `mode` from whatever is on the screen, and waits for stock's tables.
pub fn mode_to(k: &mut Keys, mode: u8) {
    if features(k).hdr != mode {
        home(k);
        hdr_to(k, mode);
        k.go("wait 8000");
    }
}

/// Another mode and `mode` again: stock loads its tables anew.
pub fn again(k: &mut Keys, mode: u8) {
    mode_to(k, if mode == 4 { 2 } else { 4 });
    if mode != 4 {
        mode_to(k, 5 - mode); // the load before is then one on Normal: the first writes of a load depend on it
    }
    mode_to(k, mode);
}

/// From whatever is on the screen, not armed yet.
pub fn arm(k: &mut Keys) {
    home(k);
    open_dev(k);
    hold(k, "ok", 3500);
    assert_eq!(state(k), ARMED, "armed by the hold");
}

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Status {
    pub error: u8,
    pub state: u8,
    pub mode: u8,
    pub hdr: bool,
    pub shown: bool,
    pub applied: bool,
    pub source: u8,
    pub start_mode: u8,
    pub loads: u8,
    pub crc: u32,
    pub commits: u16,
    /// `LS_*` of `live.h`.
    pub stages: u8,
    /// ... of the backlight.
    pub backlight: u8,
    pub strength: u8,
}

pub fn read(reply: &[u8]) -> Status {
    assert_eq!((reply.len(), reply[0], reply[2] >> 4), (16, OPCODE, 2), "{reply:02x?}");
    Status {
        error: reply[1],
        state: reply[2] & 15,
        mode: reply[3] & 7,
        hdr: reply[3] & 8 != 0,
        shown: reply[3] & 16 != 0,
        applied: reply[3] & 32 != 0,
        source: reply[4] & 15,
        start_mode: reply[4] >> 4,
        loads: reply[5],
        crc: u32::from_be_bytes(reply[8..12].try_into().unwrap()),
        commits: u16::from_be_bytes([reply[12], reply[13]]),
        stages: reply[15] & 63,
        backlight: reply[15] & 0xC0,
        strength: reply[14] >> 2,
    }
}

pub fn status(k: &mut Keys) -> Status {
    read(&command(k, STATUS_CMD, &[]))
}

pub fn begin_with(k: &mut Keys, base: u8, crc: u32) -> u8 {
    let mut args = vec![base];
    args.extend(crc.to_be_bytes());
    command(k, BEGIN, &args)[1]
}

/// The chunks by which `to` differs from `from`, as `firmware/livecal/format2.py` makes them; the CRC goes with the commit.
pub fn changes(from: &[u8], to: &[u8]) -> Vec<(usize, Vec<u8>)> {
    let differs = |i: usize| i >= SEQUENCE && from[i] != to[i];
    let (mut out, mut i) = (Vec::new(), 0);
    while i < to.len() {
        if differs(i) {
            let end = (i + 24).min(to.len());
            let last = (i..end).rev().find(|&j| differs(j)).unwrap();
            out.push((i, to[i..=last].to_vec()));
            i = last;
        }
        i += 1;
    }
    out
}

/// Sends `to` on top of `from`; the number of messages it took.
pub fn update(k: &mut Keys, base: u8, from: &[u8], to: &[u8]) -> usize {
    assert_eq!(begin_with(k, base, crc_of(to)), 0, "begin");
    let parts = changes(from, to);
    for (at, data) in &parts {
        assert_eq!(command(k, DATA, &chunk(*at, data))[1], 0, "data at {at}");
    }
    assert_eq!(command(k, COMMIT, &crc_of(to).to_be_bytes())[1], 0, "commit");
    parts.len() + 2
}
