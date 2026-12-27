//! What the stored-table tests share: the packed form, blocks that name tables, and page 4.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]
#![allow(dead_code)] // each test file uses a part

use crate::custom_menu_live_cube_support::*;
use crate::custom_menu_live_support::*;
use crate::custom_menu_message_support::*;
use crate::custom_menu_support::*;

/// `live.h` `LC_TABLE_AT`: Reference, Reference zoned.
pub(crate) const TABLE_AT: [u32; 2] = [0x4000, 0x9800];
pub(crate) const KEEP: u8 = 13;
pub(crate) const APP_ID: u32 = 0xC927_621C;
pub(crate) const TOOK_STORED: u8 = 7;
/// `live.h` `LC_T_*` and `LC_W_*`.
pub(crate) const T_NONE: u8 = 0;
pub(crate) const T_HELD: u8 = 2;
pub(crate) const T_REFUSED: u8 = 3;
pub(crate) const W_OK: u8 = 0;
pub(crate) const W_NO_BLOCK: u8 = 2;
pub(crate) const W_DAMAGED: u8 = 3;
pub(crate) const W_TOO_FAR: u8 = 4;
pub(crate) const W_APP: u8 = 5;
pub(crate) const W_UNIT: u8 = 6;
pub(crate) const ZONED: u8 = 16;

/// The emulator's factory table is blank.
pub(crate) fn unit() -> u32 {
    crc32(&[0xFF; 0xF8A])
}

/// A table as it is kept: 12-bit offsets from stock's identity in steps of 16, two in three bytes.
pub(crate) fn pack_table(table: &Table, stock: &Table) -> Vec<u8> {
    let offsets: Vec<u16> = table
        .iter()
        .flatten()
        .zip(stock.iter().flatten())
        .map(|(&w, &s)| (((i32::from(w) - i32::from(s) + 8) >> 4).clamp(-2048, 2047) & 0xFFF) as u16)
        .collect();
    let byte = |v: u16| (v & 0xFF) as u8;
    offsets
        .as_chunks::<2>()
        .0
        .iter()
        .flat_map(|&[a, b]| [byte(a), byte(a >> 8 | (b & 15) << 4), byte(b >> 4)])
        .collect()
}

/// What the monitor makes of a packed table: every word within 8 of the file's.
pub(crate) fn unpacked(packed: &[u8], stock: &Table) -> Table {
    let raw: Vec<i32> = packed
        .as_chunks::<3>()
        .0
        .iter()
        .flat_map(|&[a, b, c]| [i32::from(a) | i32::from(b & 15) << 8, i32::from(b >> 4) | i32::from(c) << 4])
        .collect();
    stock
        .iter()
        .enumerate()
        .map(|(p, words)| {
            std::array::from_fn(|c| (i32::from(words[c]) + (((raw[3 * p + c] ^ 0x800) - 0x800) << 4)) as u16)
        })
        .collect()
}

/// `block` naming the tables (Reference, zoned), made for `app` and `unit`.
pub(crate) fn naming_for(mut block: Vec<u8>, tables: [Option<&[u8]>; 2], app: u32, unit: u32) -> Vec<u8> {
    for (entry, table) in tables.iter().enumerate() {
        if let Some(table) = table {
            block[28] |= 1 << entry;
            block[40 + 4 * entry..44 + 4 * entry].copy_from_slice(&crc32(table).to_le_bytes());
        }
    }
    block[48..52].copy_from_slice(&app.to_le_bytes());
    block[52..56].copy_from_slice(&unit.to_le_bytes());
    seal(block)
}

pub(crate) fn naming(block: Vec<u8>, tables: [Option<&[u8]>; 2]) -> Vec<u8> {
    naming_for(block, tables, APP_ID, unit())
}

pub(crate) fn identity_of_stock() -> Option<Table> {
    Some(stock_identity(&Keys::power_on(&live_build()?)))
}

/// Stock's table, and two of our own as the monitor holds them, with their packed bytes.
pub(crate) fn ours(stock: &Table) -> ([Table; 2], [Vec<u8>; 2]) {
    let packed = [pack_table(&mild(stock, 300), stock), pack_table(&mild(stock, 200), stock)];
    ([unpacked(&packed[0], stock), unpacked(&packed[1], stock)], packed)
}

#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub(crate) struct Stored {
    pub(crate) state: u8,
    pub(crate) why: [u8; 2],
    pub(crate) taken: u8,
    pub(crate) crc: u32,
}

pub(crate) fn stored_page(k: &mut Keys) -> Stored {
    let r = command(k, GET, &[4]);
    assert_eq!((r.len(), r[0], r[1], r[2]), (16, OPCODE, 0, 0xE4), "{r:02x?}");
    Stored { state: r[3], why: [r[4], r[5]], taken: r[6], crc: u32::from_be_bytes(r[9..13].try_into().unwrap()) }
}

/// Stock's download holds `table` now.
pub(crate) fn holds(k: &Keys, table: &Table, what: &str) {
    assert_eq!(differs(&downloaded(k), table), 0, "{what}");
}

/// A copy: where, its block, and what stands where its tables belong.
pub(crate) type Copy<'a> = (usize, &'a [u8], [&'a [u8]; 2]);

pub(crate) fn with_copies(copies: &[Copy]) -> Option<Monitor> {
    let mut monitor = live_build()?;
    for (at, block, tables) in copies {
        monitor.image.put(COPIES[*at], block).unwrap();
        for (table_at, table) in TABLE_AT.iter().zip(tables) {
            monitor.image.put(COPIES[*at] + table_at, table).unwrap();
        }
    }
    Some(monitor)
}

/// The computer's way: each table first, set aside, then the block that names them.
pub(crate) fn send_with_tables(k: &mut Keys, block: &[u8], tables: &[Table]) {
    for (entry, table) in tables.iter().enumerate() {
        send_table(k, table);
        assert_eq!(cube(k, KEEP, &[u8::try_from(entry).unwrap()]), 0, "keep {entry}");
    }
    update(k, DEFAULTS, &defaults(), block);
    k.go("wait 8000");
}
