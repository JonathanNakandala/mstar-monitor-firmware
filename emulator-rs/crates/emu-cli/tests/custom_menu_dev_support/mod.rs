//! The developer build of the Custom menu (`menu_dev.bin`, `firmware/devload`): the messages of opcode B5 that only it has, and the
//! programs that the tests send.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_testkit::repo_file;

use crate::custom_menu_message_support::*;
use crate::custom_menu_support::*;

pub const TICK: u8 = 1;
pub const VALUE: u8 = 2;
pub const CURVE: u8 = 3;
pub const READY: u32 = 3;
pub const STOP: u8 = 4;
pub const LOG: u8 = 5;
/// Byte offsets into `struct dl` (`devload.h`).
pub const HOOK: u32 = 4;
pub const LAST_COMMAND: u32 = 28;
pub const RUNS: u32 = 32;
pub const FAULTS: u32 = 36;
pub const LAST_RUN: u32 = 40;
pub const ARMED_AT: u32 = 48;
pub const VALUE_AT: u32 = 56;

pub fn developer() -> Option<Monitor> {
    use_build("menu_dev");
    good("fixes")
}

/// Booted, master on, on the arming row.
pub fn on_arm_row(monitor: &Monitor) -> Keys {
    let mut k = booted(monitor);
    enter(&mut k);
    select(&mut k, MASTER);
    open_dev(&mut k);
    k
}

pub fn armed(monitor: &Monitor) -> Keys {
    let mut k = on_arm_row(monitor);
    hold(&mut k, "ok", 3500);
    assert_eq!(state(&k), ARMED, "armed by the hold");
    k
}

pub fn begin(length: u16, crc: u32, abi: u8, hook: u8) -> Vec<u8> {
    let mut args = length.to_be_bytes().to_vec();
    args.extend(crc.to_be_bytes());
    args.extend([abi, hook]);
    args
}

/// Uploads `image` as `devload_ctl.py` does; every message must be accepted.
pub fn upload(k: &mut Keys, image: &[u8], hook: u8) {
    let length = u16::try_from(image.len()).unwrap();
    assert_eq!(command(k, BEGIN, &begin(length, crc32(image), 1, hook))[1], 0, "begin");
    for (i, part) in image.chunks(24).enumerate() {
        assert_eq!(command(k, DATA, &chunk(24 * i, part))[1], 0, "data {i}");
    }
    let reply = command(k, COMMIT, &[]);
    assert_eq!((reply[1], u32::from(reply[2])), (0, READY), "commit");
}

/// An example program as built from `firmware/devload/examples/<name>.c` (`test_devload.py` holds the two together).
pub fn example(name: &str) -> Vec<u8> {
    let path = repo_file(&format!("firmware/devload/examples/{name}.rv32.txt")).unwrap();
    let text = std::fs::read_to_string(path).unwrap();
    let text = text.trim();
    (0..text.len() / 2).map(|i| u8::from_str_radix(&text[2 * i..2 * i + 2], 16).unwrap()).collect()
}

pub fn words(values: &[u32]) -> Vec<u8> {
    values.iter().flat_map(|v| v.to_le_bytes()).collect()
}
