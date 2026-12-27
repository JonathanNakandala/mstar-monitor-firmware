//! The Custom menu's HDR modes on a modeled HDR10 source: the order of the HDR row and the Smart HDR setting under it,
//! "Reference" clipping, "Pleasing" never above stock Vivid, its roll-off from the source's own metadata and BT.2020
//! primaries whatever the source says, and the flash block's curve. Set `MENU_IMAGES` to the folder holding `fixes.bin`. Emulator only: the
//! tables are what the firmware downloads, not light.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]
#![allow(unused_imports, clippy::float_cmp)]

mod custom_menu_source;
mod custom_menu_support;
#[path = "../../emu-machine/tests/flash_boot_support/mod.rs"]
mod flash_boot_support;
mod menu_keys_support;
#[path = "../../emu-machine/tests/safe_loader_support/mod.rs"]
mod safe_loader_support;

use custom_menu_source::*;
use custom_menu_support::*;
use emu_testkit::skip_unless;

const SETTINGS_PTR: u32 = 0x3B_FD70;
const PROFILE_FLASH: u32 = 0x00a3_0000;
/// Stock's source primaries record: one word, then x, y of red, green, blue and white as floats.
const PRIMARIES: u32 = 0x47_35F0;

fn smart_hdr(k: &Keys) -> u8 {
    k.byte(k.word_at(SETTINGS_PTR) + 0xc3c) & 0x90
}

fn look_to(k: &mut Keys, presses: usize) {
    open_screen(k, HDR_SCREEN);
    for _ in 0..presses {
        select(k, LOOK);
    }
    leave_screen(k, HDR_SCREEN);
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_hdr_row_runs_through_the_modes_on_the_right_stock_setting() {
    let monitor = skip_unless!(good("fixes"));
    let mut k = custom_with(&monitor, HDR10, &[]);
    for (mode, setting) in [(2, 0x80), (3, 0x80), (4, 0x90), (1, 0x80), (0, 0x80)] {
        if mode == 1 && live_menu() {
            continue; // not offered there
        }
        // Stock leaves Smart HDR where the mode before it had it: here the list comes straight from Pleasing.
        let setting = if mode == 0 && live_menu() { 0x90 } else { setting };
        hdr_to(&mut k, mode);
        k.go("wait 8000");
        assert_eq!(features(&k).hdr, mode);
        assert_eq!(smart_hdr(&k), setting, "mode {mode}");
        set(&mut k, 0xE7, 9);
        assert_eq!(features(&k).hdr, mode, "DDC cannot choose a mode");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn reference_clips_at_330_and_is_the_same_table_zoned() {
    let monitor = skip_unless!(good("fixes"));
    if live_menu() {
        return; // zoned has a limit of its own there: custom_menu_live_limit.rs
    }
    let mut k = custom_with(&monitor, HDR10, &[]);
    hdr_to(&mut k, 2);
    let steady = lut(&mut k);
    hdr_to(&mut k, 3);
    assert_eq!(lut(&mut k), steady, "the same colour treatment");
    select(&mut k, MASTER);
    let stock = lut(&mut k);
    let top = f64::from(*steady.iter().max().unwrap()) / f64::from(LUT_FULL);
    eprintln!("Reference's top: {top:.5} of 10000 cd/m2; stock Normal's: {}", stock.iter().max().unwrap());
    assert!((0.0316..=0.0334).contains(&top), "clip at 330 cd/m2");
    assert!(never_above(&steady, &stock));
    let clip = *steady.iter().max().unwrap();
    let below: Vec<usize> = (0..512).filter(|&i| stock[i] < clip - clip / 64).collect();
    assert!(below.len() > 200);
    for i in below {
        assert!(steady[i].abs_diff(stock[i]) <= (stock[i] >> 10).max(1), "entry {i}: stock below the clip");
    }
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pleasing_looks_never_exceed_stock_vivid() {
    let monitor = skip_unless!(good("fixes"));
    let tagged = metadata(BT2020, 1000, 1000, 400);
    let mut k = custom_with(&monitor, HDR10, &tagged);
    hdr_to(&mut k, 4);
    let lively = lut(&mut k);
    look_to(&mut k, 1);
    let vivid = lut(&mut k);
    look_to(&mut k, 1);
    let natural = lut(&mut k);
    select(&mut k, MASTER);
    assert_eq!(smart_hdr(&k), 0x90, "stock Vivid remains");
    let stock = lut(&mut k);
    assert_eq!(vivid, stock, "Look Vivid is stock Vivid");
    assert!(never_above(&lively, &vivid) && never_above(&natural, &lively));
    let sum = |t: &[u32]| t.iter().map(|&v| u64::from(v >> 8)).sum::<u64>();
    assert!(sum(&natural) < sum(&lively) && sum(&lively) < sum(&vivid), "three different looks");
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pleasing_rolls_off_from_what_the_source_sent() {
    let monitor = skip_unless!(good("fixes"));
    let table = |fall: u16, clip: bool| {
        let mut k = custom_with(&monitor, HDR10, &metadata(BT2020, 4000, 3000, fall));
        hdr_to(&mut k, 4);
        look_to(&mut k, 1);
        if clip {
            open_screen(&mut k, HDR_SCREEN);
            select(&mut k, TONE);
            leave_screen(&mut k, HDR_SCREEN);
            assert_eq!(features(&k).tone, 2);
        }
        lut(&mut k)
    };
    let sane = table(400, false);
    // MaxFALL above MaxCLL: stock swaps the whole block for its default (MaxCLL 10000).
    let distrusted = table(3500, false);
    assert_eq!(distrusted, sane, "the source's peaks, not the default");
    let clipped = table(400, true);
    assert_ne!(clipped, sane, "Highlights: roll-off by default, clip by choice");
    assert!(never_above(&sane, &clipped), "a roll-off stays under the clip");
}

fn source_primaries(k: &Keys) -> Vec<f32> {
    (0..6).map(|i| f32::from_bits(k.word_at(PRIMARIES + 4 + 4 * i))).collect()
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn pleasing_takes_bt2020_whatever_the_source_says() {
    let monitor = skip_unless!(good("fixes"));
    // No BT.2020 declaration (stock then uses the mastering display's P3), and RGB BT.2020 over DisplayPort.
    for colorimetry in ["bt709", "bt2020"] {
        let signal = format!(r#"{{"timing":"cta:97","hdr":"hdr10","colorimetry":"{colorimetry}"}}"#);
        let mut k = custom_with(&monitor, &signal, &metadata(P3, 1000, 1000, 400));
        hdr_to(&mut k, 4);
        k.go("wait 8000");
        let ours = source_primaries(&k);
        select(&mut k, MASTER);
        // Stock builds its matrix again when HDR is entered again.
        plug(&mut k, &signal, &metadata(P3, 1001, 1000, 400));
        k.go("wait 30000");
        let stock = source_primaries(&k);
        eprintln!("{colorimetry}: Pleasing {ours:?}\nstock Vivid {stock:?}");
        assert!((stock[2] - 0.265).abs() < 0.002, "{colorimetry}: stock takes the mastering display's green");
        for (i, want) in [0.708, 0.292, 0.170, 0.797, 0.131, 0.046].into_iter().enumerate() {
            assert!((ours[i] - want).abs() < 0.002, "{colorimetry}: ours is BT.2020, {i}: {ours:?}");
        }
    }
}

fn crc32(data: &[u8]) -> u32 {
    !data
        .iter()
        .fold(!0_u32, |c, &b| (0..8).fold(c ^ u32::from(b), |c, _| c >> 1 ^ (0xedb8_8320 & 0_u32.wrapping_sub(c & 1))))
}

/// The sector profile.py writes: an empty "HDRP" block, then the extension with a Reference curve and clip.
fn sector(clip: u16, curve: impl Fn(u32) -> u16) -> Vec<u8> {
    let mut choices = vec![0_u8; 1976];
    for at in [2, 990] {
        choices[at] = 75; // contrast
    }
    let mut modes = vec![0_u8; 136];
    modes.extend([1, 0]); // Reference: has a curve
    modes.extend(clip.to_le_bytes());
    modes.extend((0..65).flat_map(|i| curve(i).to_le_bytes()));
    modes.extend([0, 0]);
    for _ in 0..2 {
        modes.extend((0..65_u16).flat_map(|i| (i * 1020).to_le_bytes()));
    }
    let head = |magic: &[u8], length: usize, body: &[u8]| {
        let mut out = magic.to_vec();
        out.extend(1_u16.to_le_bytes());
        out.extend(u16::try_from(length).unwrap().to_le_bytes());
        out.extend(crc32(body).to_le_bytes());
        out.extend(body);
        out
    };
    let mut out = head(b"HDRP", 1988, &choices);
    out.extend(head(b"HDRX", 544, &modes));
    out
}

#[test]
#[ignore = "full boots; needs the dump and MENU_IMAGES"]
fn the_blocks_curve_and_clip_shape_reference() {
    if !info()["symbols"]["live_loads"].is_null() {
        return; // reads format 2 only: custom_menu_live.rs
    }
    let mut plain = skip_unless!(good("fixes"));
    let table = |monitor: &Monitor| {
        let mut k = custom_with(monitor, HDR10, &[]);
        hdr_to(&mut k, 2);
        lut(&mut k)
    };
    let stock_curve = table(&plain);
    plain.image.put(PROFILE_FLASH, &sector(200, |i| u16::try_from(i * 1020 * 9 / 10).unwrap())).unwrap();
    let shaped = table(&plain);
    let top = f64::from(*shaped.iter().max().unwrap()) / f64::from(LUT_FULL);
    assert!((0.0190..=0.0202).contains(&top), "clip 200 from the block: {top}");
    assert!(never_above(&shaped, &stock_curve) && shaped != stock_curve);
    assert!(shaped[100] < stock_curve[100], "the curve acts below the clip");
}
