//! Messages of opcode `B5` to the live menu, and the screen on which holding SELECT lets it take them.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_core::{Addr, Width};
use emu_machine::DdcHost;

use crate::custom_menu_support::*;

pub const DEV_ROW: u32 = SIGNAL;
pub const DISARMED: u32 = 0;
pub const ARMED: u32 = 1;
pub const OPCODE: u8 = 0xB5;
pub const STATUS_CMD: u8 = 0;
pub const BEGIN: u8 = 1;
pub const DATA: u8 = 2;
pub const COMMIT: u8 = 3;
/// Byte offset of the state in the block's `struct dl` (`firmware/livecal/live_dl.h`).
const STATE: u32 = 0;

pub fn field(k: &Keys, at: u32) -> u32 {
    k.word_at(symbol("dev") + at)
}

pub fn state(k: &Keys) -> u32 {
    field(k, STATE)
}

pub fn poke(k: &mut Keys, address: u32, value: u32) {
    k.run.m.map.write(Addr::new(address), Width::Word, value).unwrap();
}

/// Holds one key for `ticks` and lets go.
pub fn hold(k: &mut Keys, key: &str, ticks: u32) {
    k.go(&format!("press {key}\nwait {ticks}\nrelease\nwait 300"));
}

/// From the home screen with the master on into Live calibration, on the arming row.
pub fn open_dev(k: &mut Keys) {
    open_screen(k, DEV_ROW);
}

/// The data bytes of the reply to one payload; empty for the null message.
pub fn send(k: &mut Keys, payload: &[u8]) -> Vec<u8> {
    let reply = DdcHost::new(&mut k.run.m, &[]).send(payload, 0, 2).unwrap();
    // Armed, B5 never reaches the stock parser, which is how the host tells that a message was taken.
    let ours = reply.ended == "the main loop did not take the message" && reply.data().first() == Some(&OPCODE);
    assert!(ours || reply.ended == "replied", "{payload:02x?}: {}", reply.ended);
    reply.data().to_vec()
}

pub fn command(k: &mut Keys, command: u8, args: &[u8]) -> Vec<u8> {
    let mut payload = vec![OPCODE, command];
    payload.extend_from_slice(args);
    send(k, &payload)
}

pub fn crc32(data: &[u8]) -> u32 {
    !data.iter().fold(!0_u32, |c, &b| {
        (0..8).fold(c ^ u32::from(b), |c, _| (c >> 1) ^ (0xEDB8_8320 & 0_u32.wrapping_sub(c & 1)))
    })
}

pub fn chunk(offset: usize, data: &[u8]) -> Vec<u8> {
    let mut args = u16::try_from(offset).unwrap().to_be_bytes().to_vec();
    args.extend_from_slice(data);
    args
}
