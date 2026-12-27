//! The Custom menu block's failure cases, and what differs from stock while everything is off. The faulty copies are
//! the loader's test modules packed as slot code. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports)]

mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_support::*;
use emu_core::{Addr, Width};
use emu_testkit::skip_unless;
use std::collections::BTreeMap;

/// The menu, entered: the block is the code that runs.
fn block_works(monitor: &Monitor, what: &str) {
    let mut k = booted(monitor);
    assert_eq!(hooked(&k), MENU, "{what}");
    enter(&mut k);
    select(&mut k, MASTER);
    assert_eq!(features(&k).master, 1, "{what}");
}

/// The menu is stock: its tables, its count, and no hook of the block.
fn menu_is_stock(monitor: &Monitor, what: &str) {
    let mut k = booted(monitor);
    assert_eq!(hooked(&k), 0, "{what}");
    assert_eq!(k.word_at(PAGE_LIST), STOCK_LIST, "{what}");
    others(&mut k);
    k.tap("up", 1);
    assert_eq!(k.focus(), OTHERS_LAST, "{what}");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_faulty_newer_copy_gives_way_to_the_menu_block() {
    for bad in ["crash", "hang", "misaligned", "wild_jump", "silent"] {
        let code = pack(&code(bad), COPY_A, 2);
        let mut mon = skip_unless!(stack("fixes", &code, &block_slot(COPY_B, 1)));
        let seen = boots(&mut mon, 3);
        assert_eq!(seen.last(), Some(&Saw::Runs('B')), "{bad}: {seen:?}");
        block_works(&mon, bad);
        // The block is told why it runs: the newer copy is set aside (flag 2).
        assert_eq!(booted(&mon).word_at(symbol("start_flags")) & 2, 2, "{bad}");
        eprintln!("{bad}: {seen:?}");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_damaged_or_missing_copy_is_passed_over() {
    let good_b = block_slot(COPY_B, 1);
    let mut flipped = block_slot(COPY_A, 2);
    *flipped.last_mut().unwrap() ^= 1;
    let cut = block_slot(COPY_A, 2)[..4096].to_vec();
    for (what, a) in [("one bit", flipped), ("half written", cut), ("erased", Vec::new())] {
        let mon = skip_unless!(stack("fixes", &a, &good_b));
        let k = booted(&mon);
        assert_eq!((k.run.manager_phase(), k.run.which()), (ACTIVE, 'B'), "{what}");
        block_works(&mon, what);
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn with_no_good_copy_the_menu_is_stock() {
    let mon = skip_unless!(stack("fixes", &[], &[]));
    menu_is_stock(&mon, "no copy");
    for bad in ["crash", "hang", "silent"] {
        let mut mon = skip_unless!(stack("fixes", &pack(&code(bad), COPY_A, 1), &[]));
        let seen = boots(&mut mon, 4);
        assert_eq!(seen.last(), Some(&Saw::Stock), "{bad}: {seen:?}");
        menu_is_stock(&mon, bad);
        eprintln!("only {bad}: {seen:?}");
    }
}

/// A foreign byte at a feature's place: the block writes nothing and is not vouched for.
#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn a_foreign_byte_at_a_hook_place_installs_nothing() {
    let mon = skip_unless!(good("stock"));
    let mut k = Keys::power_on(&mon);
    let at = 0x2D_CEB8;
    let mut byte = k.run.m.read_memory(at + 3, 1).unwrap();
    byte[0] ^= 2; // the low byte of a call's offset, in a routine the test never lets run on
    k.run.m.write_memory(at + 3, &byte).unwrap();
    let before = k.run.m.read_memory(at, 4).unwrap();
    assert!(k.run.passes(1) && k.run.m.advance(30_000).is_ok());
    let _ = k.run.passes(5);
    assert_eq!(k.run.m.read_memory(at, 4).unwrap(), before);
    k.run.m.write_memory(at + 3, &[byte[0] ^ 2]).unwrap();
    assert_eq!(hooked(&k), 0);
}

/// Registers of the scaler bank (all sub-banks) and of the generator's bank; unmodelled ones read 0.
fn registers(k: &mut Keys) -> Vec<u8> {
    let mut read = |at: u32| u8::try_from(k.run.m.map.read(Addr::new(at), Width::Byte).unwrap_or(0)).unwrap();
    let select = read(0xA020_5E00);
    let mut out = Vec::new();
    for sub in 0..=0x24u32 {
        k.run.m.map.write(Addr::new(0xA020_5E00), Width::Byte, sub).unwrap();
        let mut read = |at: u32| u8::try_from(k.run.m.map.read(Addr::new(at), Width::Byte).unwrap_or(0)).unwrap();
        out.extend((1..0x200).filter(|o| o % 4 < 2).map(|i| read(0xA020_5E00 + i)));
    }
    k.run.m.map.write(Addr::new(0xA020_5E00), Width::Byte, u32::from(select)).unwrap();
    out
}

struct Seen {
    registers: Vec<u8>,
    eeprom: Vec<u8>,
    ddc: Vec<Vec<u8>>,
    code: Vec<u8>,
    focus: Vec<u32>,
}

const CODE: (u32, usize) = (0x20_8000, 0x38_2000 - 0x20_8000); // the code stock write-protects

/// The same key walk (the nine main rows and back), idle time and DDC reads.
fn walk(mon: &Monitor) -> Seen {
    let mut k = booted(mon);
    let mut focus = vec![k.focus()];
    for _ in 0..8 {
        k.tap("down", 1);
        focus.push(k.focus());
    }
    k.tap("back", 1);
    k.go("wait 10000");
    let ddc =
        [0x10, 0x12, 0x14, 0x16, 0x60, 0xC8, 0xDC, 0xE7, 0xEA, 0xEF, 0xF0].iter().map(|&c| get(&mut k, c)).collect();
    Seen {
        registers: registers(&mut k),
        eeprom: k.run.m.eeprom_data().unwrap(),
        ddc,
        code: k.run.m.read_memory(CODE.0, CODE.1).unwrap(),
        focus,
    }
}

/// Byte ranges at which two equally long slices differ, as (run-time address, length) with gaps under 4 joined.
fn differences(a: &[u8], b: &[u8]) -> BTreeMap<u32, u32> {
    let mut out: BTreeMap<u32, u32> = BTreeMap::new();
    for i in (0..a.len()).filter(|&i| a[i] != b[i]) {
        let at = CODE.0 + u32::try_from(i).unwrap();
        match out.iter_mut().next_back() {
            Some((&start, len)) if at < start + *len + 4 => *len = at - start + 1,
            _ => drop(out.insert(at, 1)),
        }
    }
    out
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn with_everything_off_only_the_menu_hooks_and_the_two_records_differ() {
    for name in ["stock", "fixes"] {
        let without = skip_unless!(app(name));
        let a = walk(&monitor(without));
        let b = walk(&skip_unless!(good(name)));
        assert_eq!(a.focus, b.focus, "{name}: the main menu walk");
        assert_eq!(a.ddc, b.ddc, "{name}: DDC replies");
        let regs = a.registers.iter().zip(&b.registers).filter(|(x, y)| x != y).count();
        assert_eq!(regs, 0, "{name}: scaler registers");
        let eeprom: Vec<_> = (0..a.eeprom.len()).filter(|&i| a.eeprom[i] != b.eeprom[i]).collect();
        assert!(eeprom.iter().all(|&i| (RECORD..RECORD + 16).contains(&i)), "{name}: EEPROM {eeprom:x?}");
        // Code: the menu hooks and the loader's one call, nothing else.
        let hooks: Vec<u32> = info()["hooks"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|h| {
                h["group"] == 1
                    || (name == "stock" && h["group"].as_u64().unwrap() & FIXES != 0)
                    || h["group"] == FIX_RANGE
            })
            .map(|h| u32::try_from(h["address"].as_u64().unwrap()).unwrap())
            .chain([LAST_CALL])
            .collect();
        let diff = differences(&a.code, &b.code);
        let other: Vec<_> = diff.iter().filter(|(at, _)| !hooks.iter().any(|h| **at >= *h && **at < h + 7)).collect();
        assert!(other.is_empty(), "{name}: other code bytes differ {other:x?}");
        eprintln!("{name}: {} code ranges, EEPROM {eeprom:x?}", diff.len());
    }
}
