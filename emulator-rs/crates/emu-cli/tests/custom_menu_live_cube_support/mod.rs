//! The 3D table's messages and what stock's download records hold (`custom_menu_live_cube.rs`).
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use crate::custom_menu_live_support::*;
use crate::custom_menu_message_support::*;
use crate::custom_menu_support::*;

pub const POINTS: usize = 4944;
pub const GET: u8 = 7;
pub const SELECT: u8 = 9;
pub const CUBE_BEGIN: u8 = 10;
pub const CUBE_DATA: u8 = 11;
pub const CUBE_COMMIT: u8 = 12;
pub const SENT: u8 = 5;
pub const WITH_MODE: u8 = 1;
/// `cal.h` `R_*`.
pub const APPLIED: u8 = 1;
pub const HDR_ROW: u8 = 14;
/// Page flags.
pub const F_SENT: u8 = 4;
pub const F_REGISTERS: u8 = 8;
/// Page "taken by the last download".
pub const TOOK_STOCK: u8 = 0;
pub const TOOK_SENT: u8 = 6;
pub const RECORDS: u32 = 0x80CA_5000;
pub const IDENTITY: u32 = 0x40_07D8;
pub const WINDOW0_PORT: u32 = 0x4E_D994;
pub const SDR: &str = r#"{"timing":"cta:97"}"#;

pub type Table = Vec<[u16; 3]>;

pub fn downloaded(k: &Keys) -> Table {
    let data = k.run.m.read_memory(RECORDS, POINTS * 32).unwrap();
    data.as_chunks::<32>()
        .0
        .iter()
        .map(|r| {
            let bits = u128::from_le_bytes(r[..16].try_into().unwrap());
            std::array::from_fn(|c| ((bits >> (7 * 8 + 4 + 16 * c)) & 0xFFFF) as u16)
        })
        .collect()
}

pub fn stock_identity(k: &Keys) -> Table {
    let data = k.run.m.read_memory(IDENTITY, POINTS * 12).unwrap();
    data.as_chunks::<12>()
        .0
        .iter()
        .map(|r| std::array::from_fn(|c| u16::from_le_bytes([r[4 * c], r[4 * c + 1]])))
        .collect()
}

pub fn differs(a: &Table, b: &Table) -> usize {
    a.iter().zip(b).filter(|(x, y)| x != y).count()
}

pub fn bytes(table: &Table) -> Vec<u8> {
    table.iter().flatten().flat_map(|w| w.to_le_bytes()).collect()
}

/// The first `points` points with their first word down by a fiftieth.
pub fn mild(stock: &Table, points: usize) -> Table {
    stock
        .iter()
        .enumerate()
        .map(|(i, p)| if i < points { [(u32::from(p[0]) * 49 / 50) as u16, p[1], p[2]] } else { *p })
        .collect()
}

/// `cal_load_test`: T1, T2 on either axis, T4.
pub fn test_table(stock: &Table, test: u8) -> Table {
    stock
        .iter()
        .map(|p| {
            let mut w = *p;
            if w[0] != 0 {
                match test {
                    1 => w[0] = (u32::from(w[0]) * 4 / 5) as u16,
                    2 | 3 => {
                        let axis = usize::from(test - 1);
                        w[axis] = (0x8000 + (i32::from(w[axis]) - 0x8000) * 4 / 5) as u16;
                    }
                    _ => {
                        if ((u32::from(w[0]) - 4096) * 16 + 219 * 128) / (219 * 256) >= 8 {
                            w[0] -= 0x1000;
                        }
                    }
                }
            }
            w
        })
        .collect()
}

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Page {
    pub error: u8,
    pub choice: u8,
    pub reason: u8,
    pub taken: u8,
    pub flags: u8,
    pub crc: u32,
    pub registers: [u8; 2],
}

pub fn page_of(reply: &[u8]) -> Page {
    assert_eq!((reply.len(), reply[0], reply[2]), (16, OPCODE, 0xE3), "{reply:02x?}");
    Page {
        error: reply[1],
        choice: reply[3] & 7,
        reason: reply[4],
        taken: reply[5],
        flags: reply[6],
        crc: u32::from_be_bytes(reply[9..13].try_into().unwrap()),
        registers: [reply[14], reply[15]],
    }
}

pub fn page(k: &mut Keys) -> Page {
    page_of(&command(k, GET, &[3]))
}

pub fn cube(k: &mut Keys, what: u8, args: &[u8]) -> u8 {
    page_of(&command(k, what, args)).error
}

pub fn begin_cube(k: &mut Keys, coding: u8, data: &[u8]) -> u8 {
    let mut args = vec![coding];
    args.extend(crc32(data).to_be_bytes());
    cube(k, CUBE_BEGIN, &args)
}

/// The chunks of `data` that differ from `base`, as the computer's side sends them.
pub fn chunks(base: &[u8], data: &[u8]) -> Vec<(usize, Vec<u8>)> {
    data.chunks(24)
        .enumerate()
        .filter(|(i, c)| base[24 * i..24 * i + c.len()] != **c)
        .map(|(i, c)| (24 * i, c.to_vec()))
        .collect()
}

pub fn put_chunks(k: &mut Keys, parts: &[(usize, Vec<u8>)]) {
    for (at, data) in parts {
        assert_eq!(cube(k, CUBE_DATA, &chunk(*at, data)), 0, "data at {at}");
    }
}

pub fn commit(k: &mut Keys, data: &[u8]) -> u8 {
    cube(k, CUBE_COMMIT, &crc32(data).to_be_bytes())
}

pub fn send_table(k: &mut Keys, table: &Table) {
    let data = bytes(table);
    assert_eq!(begin_cube(k, 0, &data), 0, "begin");
    put_chunks(k, &chunks(&bytes(&stock_identity(k)), &data));
    assert_eq!(commit(k, &data), 0, "commit");
}

pub fn choose(k: &mut Keys, what: u8, flags: u8) {
    assert_eq!(cube(k, SELECT, &[what, flags]), 0, "select {what}");
    k.go("wait 8000");
}

/// Armed with the HDR row on Stock, over stock HDR Normal: what the menu's table rows ask for.
pub fn ready(monitor: &Monitor) -> Keys {
    let mut k = armed_in(monitor, 2);
    assert_eq!(command(&mut k, 8, &[0, 0])[1], 0);
    k.go("wait 8000");
    k
}

pub type Way = (&'static str, fn(&mut Keys));

/// Every way a session, or what a message chose, ends.
pub fn ways() -> [Way; 6] {
    [
        ("drop", |k| {
            command(k, DROP, &[]);
        }),
        ("B5 05", |k| {
            command(k, TO_STOCK, &[]);
        }),
        ("disarmed", |k| {
            home(k);
            open_dev(k);
            hold(k, "ok", 3500);
        }),
        ("time-out", |k| {
            let at = symbol("dev") + LAST_COMMAND_AT;
            let stamp = k.word_at(at);
            poke(k, at, stamp.wrapping_sub(1_800_000));
        }),
        ("Back to stock", |k| {
            home(k);
            select(k, BACK_TO_STOCK);
        }),
        ("manager's skip", |k| set(k, 0xEA, 0xFE40)),
    ]
}
