//! The input-signal rules that need no boot: off by default, rows tagged and unique,
//! strict values, cable defaults zero, detach, a write does not change the read, the picture-preset strobes clear
//! themselves, the store-site list. The boot runs (UI state reaches 0x10; never without the signal) are.
//! The register file is the real one with the checked-in `registers.json` strict table; the tests skip without it.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::rules::boot_rules;
use emu_bus::{DocumentedData, MapControl, RegisterFile, StrictTable, XC_BANK};
use emu_devices::inputsignal::{SignalOverlay, Tag, displayport_4k60};
use emu_testkit::{repo_file, skip_unless};
use std::collections::BTreeSet;

fn strict_bus() -> Option<RegisterFile> {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q/registers.json")?;
    let table = StrictTable::load_file(&path).unwrap();
    let rules = boot_rules(MapControl::new(), Box::new(emu_bus::rules::UnmodelledBdma), &DocumentedData::embedded());
    Some(RegisterFile::new(table, false, rules))
}

fn attach(bus: &mut RegisterFile) {
    let mut overlay = SignalOverlay::new();
    overlay.attach(&displayport_4k60());
    bus.set_signal(overlay.iter().collect());
}

fn detach(bus: &mut RegisterFile) {
    bus.set_signal(std::collections::BTreeMap::new());
}

#[test]
fn signal_is_off_by_default() {
    let mut bus = skip_unless!(strict_bus());
    assert!(bus.signal().is_empty());
    assert_eq!(bus.read_at(0xA026_0880, 2).unwrap(), 0);
    assert_eq!(bus.read_at(0xA02C_3CD0, 2).unwrap(), 0);
}

#[test]
fn rows_are_tagged_and_unique() {
    let rows = displayport_4k60();
    assert!(rows.iter().all(|r| matches!(r.tag, Tag::C | Tag::I | Tag::U)));
    let unique: BTreeSet<u32> = rows.iter().map(|r| r.address).collect();
    assert_eq!(unique.len(), rows.len());
    assert!(rows.iter().all(|r| (0xA000_0000..0xA100_0000).contains(&r.address)));
}

#[test]
fn attached_model_gives_the_trace_values_in_strict_mode() {
    let mut bus = skip_unless!(strict_bus());
    attach(&mut bus);
    let mut r = |a: u32, n: u32| bus.read_at(a, n).unwrap();
    assert_eq!(r(0xA02C_3CD0, 2), 4400, "MSA htotal");
    assert_eq!(r(0xA02C_3CD4, 2), 2250, "MSA vtotal");
    assert!(r(0xA02C_3CD8, 2) == 3840 && r(0xA02C_3CDC, 2) == 2160);
    assert!(r(0xA02C_3CC0, 1) == 0xCD && r(0xA02C_3CC9, 1) == 0x80);
    assert_eq!(r(0xA026_0880, 2), 0x8200, "capture h period, 1/8 unit flag");
    assert_eq!(r(0xA026_087C, 2), 2250);
    assert!(r(0xA026_0850, 2) == 2159 && r(0xA026_0854, 2) == 959);
    assert_eq!(r(0xA026_0840, 1), 0x02, "was write-only in registers.json");
    assert_eq!(r(0xA000_2588, 1), 0x04);
    assert!(r(0xA02C_185C, 2) == 0x7777 && r(0xA02C_1A81, 1) == 4);
    // The pixel clock the firmware derives: 27 x code(0x14) x 100 x Mvid / Nvid, in 10 kHz.
    let mvid = r(0xA02C_3CC0, 1) | r(0xA02C_3CC1, 1) << 8 | r(0xA02C_3CC4, 1) << 16;
    let nvid = r(0xA02C_3CC8, 1) | r(0xA02C_3CC9, 1) << 8 | r(0xA02C_3CCC, 1) << 16;
    assert_eq!(27 * r(0xA02C_1A80, 1) * 100 * mvid / nvid, 59_400);
}

#[test]
fn cable_detect_defaults_stay_zero() {
    let mut bus = skip_unless!(strict_bus());
    attach(&mut bus);
    assert_eq!(bus.read_at(0xA000_0870, 1).unwrap(), 0);
    assert_eq!(bus.read_at(0xA000_090C, 1).unwrap(), 0);
}

#[test]
fn detach_restores_zero_reads() {
    let mut bus = skip_unless!(strict_bus());
    attach(&mut bus);
    detach(&mut bus);
    assert_eq!(bus.read_at(0xA02C_3CD0, 2).unwrap(), 0);
}

#[test]
fn a_write_to_a_signal_byte_does_not_change_the_read() {
    let mut bus = skip_unless!(strict_bus());
    attach(&mut bus);
    bus.write_at(0xA026_0840, 1, 0xFF).unwrap();
    assert_eq!(bus.read_at(0xA026_0840, 1).unwrap(), 0x02);
}

#[test]
fn the_picture_preset_strobes_clear_themselves() {
    let mut bus = skip_unless!(strict_bus());
    bus.write_at(0xA020_5705, 1, 0x01).unwrap(); // bank 0x102b, index 0x41 high byte, bit 0
    assert_eq!(bus.read_at(0xA020_5705, 1).unwrap(), 0);
    bus.write_at(XC_BANK, 1, 0x23).unwrap();
    bus.write_at(0xA020_5F05, 1, 0x01).unwrap();
    assert_eq!(bus.read_at(0xA020_5F05, 1).unwrap(), 0);
    bus.write_at(XC_BANK, 1, 0x24).unwrap(); // the same byte of another sub-bank is a latch
    bus.write_at(0xA020_5F05, 1, 0x01).unwrap();
    assert_eq!(bus.read_at(0xA020_5F05, 1).unwrap(), 1);
    bus.write_at(XC_BANK, 1, 0x1C).unwrap();
    bus.write_at(0xA020_5FF9, 1, 0x80).unwrap();
    assert_eq!(bus.read_at(0xA020_5FF9, 1).unwrap(), 0);
    let sub = DocumentedData::embedded().self_clearing_sub;
    for key in [(0x1C, 0xA020_5FE9), (0x98, 0xA020_5FF9), (0x98, 0xA020_5FE9)] {
        assert!(sub.contains_key(&key), "{key:x?}");
    }
}

#[test]
fn state_store_sites_are_listed() {
    // The sites file is data of the frozen tree; the Rust side only reads it (the observer stays in the analysis layer).
    let path = skip_unless!(repo_file("emulator-rs/data/boards/dell-up2718q/state_store_sites.json"));
    let sites: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let sites = sites.as_array().unwrap();
    assert!(sites.len() > 200);
    let pcs: BTreeSet<u64> = sites.iter().map(|s| s[0].as_u64().unwrap()).collect();
    assert_eq!(pcs.len(), sites.len(), "one entry per store pc");
    assert!(sites.iter().all(|s| (0x20_0000..0x40_0000).contains(&s[0].as_u64().unwrap())));
    assert!(sites.iter().all(|s| matches!(s[4].as_u64(), Some(1 | 2 | 4))));
}
