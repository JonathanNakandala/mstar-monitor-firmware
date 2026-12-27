//! The Rust port of `emulator/hdrtrial.py` and of its test in `test_emulator_next`
//! (`test_the_live_trial_stays_in_the_calibration_staging_record`). The hdrcal live frames (F0 18 matrix, 48 F0 31 gamma
//! chunks, `data/hdr_trial_payloads.txt` from `hdrcal.live.payloads`) go through the stock DDC dispatcher of the booted
//! machine; the claim is that they change the calibration staging record only (the gamma codes, the matrix, the flags
//! 3 and 9), and that stock's HDR Normal loaders and Set VCP EA, run over a record filled with 0xA5, change nothing there.
//! Emulated HDR is not real HDR (no signal): the loaders are called directly with the vertical-blank wait stood in.
//!
//! `#[ignore]`d (one boot of 68 million instructions): `cargo test --release -p emu-machine --test hdr_trial -- --ignored`
#![allow(
    clippy::unreadable_literal,
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    dead_code
)]

mod common;
mod hdmi_support;

use common::stock_image;
use emu_aeon_exec::HookAction;
use emu_core::{Addr, Width};
use emu_machine::{DdcHost, Machine};
use hdmi_support::{boot, machine};

const STAGING: u32 = 0x48_4294;
const STAGING_LENGTH: usize = 0x3640;
const GAMMA_AT: usize = 0x180F;
const MATRIX_AT: usize = 0x3628;
/// Spins until the vertical-blank interrupt clears the flag.
const VSYNC_WAIT: u32 = 0x24_5AC7;
const VSYNC_FLAG: u32 = 0x46_BB78;
const STOCK_LOADERS: [(&str, u32); 2] = [("load HDR Normal", 0x20_877A), ("matrix apply", 0x20_87D7)];
const MARK: u8 = 0xA5;
const MATRIX: [i16; 9] = [512, 0, 0, 0, 1024, 0, 0, 0, 1024];

fn payloads() -> Vec<Vec<u8>> {
    let text =
        std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/hdr_trial_payloads.txt")).unwrap();
    text.lines()
        .filter(|l| !l.starts_with('#') && !l.is_empty())
        .map(|l| (0..l.len()).step_by(2).map(|i| u8::from_str_radix(&l[i..i + 2], 16).unwrap()).collect())
        .collect()
}

/// `TABLE14.astype(int) >> 2` as little-endian words, three channels of 256 (`np.linspace(0, 16000, 256)`).
fn gamma_codes() -> Vec<u8> {
    let one: Vec<u16> = (0..256u32).map(|i| ((f64::from(i) * 16000.0 / 255.0) as u32 >> 2) as u16).collect();
    (0..3).flat_map(|_| one.iter().flat_map(|c| c.to_le_bytes())).collect()
}

fn staging(m: &Machine) -> Vec<u8> {
    m.read_memory(STAGING, STAGING_LENGTH).unwrap()
}

/// Calls a stock loader as firmware would, the vertical-blank wait stood in by clearing its flag.
fn call_loader(m: &mut Machine, entry: u32) -> String {
    m.cpu.add_hook(
        VSYNC_WAIT,
        Box::new(|_, mem| {
            mem.store(Addr::new(VSYNC_FLAG), Width::Byte, 0)?;
            Ok(HookAction::Run)
        }),
    );
    m.cpu.r[1] -= 0x200;
    let end = match m.call(entry, &[], &[], 60_000_000) {
        Ok(_) => "returned".to_owned(),
        Err(e) => e.to_string(),
    };
    m.cpu.remove_hook(VSYNC_WAIT);
    end
}

#[test]
#[ignore = "boots the firmware: cargo test --release -p emu-machine --test hdr_trial -- --ignored"]
fn the_live_trial_stays_in_the_calibration_staging_record() {
    let Some(image) = stock_image() else { return };
    let b = boot(&image, None);
    let mut m = machine(&image, true, &b.eeprom);
    m.restore(&b.snapshot).unwrap();
    let before = staging(&m);
    let frames = payloads();
    assert_eq!(frames.len(), 49);
    let mut not_answered = Vec::new();
    for (n, frame) in frames.iter().enumerate() {
        let reply = DdcHost::new(&mut m, &[]).send(frame, 0, 2).unwrap();
        if reply.ended != "replied" {
            not_answered.push(format!("frame {n}: {}", reply.ended));
            break;
        }
    }
    assert!(not_answered.is_empty(), "{not_answered:?}");
    let after = staging(&m);
    let codes = gamma_codes();
    let matrix: Vec<u8> = MATRIX.iter().flat_map(|v| v.to_le_bytes()).collect();
    assert_eq!(&after[GAMMA_AT..GAMMA_AT + codes.len()], &codes[..], "gamma in staging");
    assert_eq!(&after[MATRIX_AT..MATRIX_AT + matrix.len()], &matrix[..], "matrix in staging");
    let flags: Vec<usize> = (0..16).filter(|&i| after[i] != 0).collect();
    assert_eq!(flags, [3, 9]);
    let expected = |i: usize| {
        (GAMMA_AT..GAMMA_AT + codes.len()).contains(&i) || (MATRIX_AT..MATRIX_AT + matrix.len()).contains(&i) || i < 16
    };
    let outside = (0..STAGING_LENGTH).filter(|&i| !expected(i) && before[i] != after[i]).count();
    assert_eq!(outside, 0, "bytes changed outside table, matrix and flags");

    let snapshot = m.snapshot();
    let mut steps: Vec<(String, usize, String)> = Vec::new();
    for (name, entry) in STOCK_LOADERS {
        m.restore(&snapshot).unwrap();
        m.write_memory(STAGING, &[MARK; STAGING_LENGTH]).unwrap();
        let end = call_loader(&mut m, entry);
        steps.push((name.to_owned(), staging(&m).iter().filter(|&&b| b != MARK).count(), end));
    }
    for value in [0xFE01u16, 0xFE00] {
        m.restore(&snapshot).unwrap();
        m.write_memory(STAGING, &[MARK; STAGING_LENGTH]).unwrap();
        let end = DdcHost::new(&mut m, &[]).set_vcp(0xEA, value, 0).unwrap().ended;
        steps.push((format!("Set VCP EA {value:#x}"), staging(&m).iter().filter(|&&b| b != MARK).count(), end));
    }
    for (name, changed, end) in &steps {
        eprintln!("{name}: {changed} staging bytes changed, ended {end}");
    }
    assert!(steps.iter().all(|(_, changed, _)| *changed == 0), "{steps:?}");
}
