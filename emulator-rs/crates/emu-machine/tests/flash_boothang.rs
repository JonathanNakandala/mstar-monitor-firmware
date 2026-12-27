//! Erased and half-written sectors of every region a boot reads. Each case is stock content
//! damaged the way a cut write leaves it, booted from reset. `BOOTHANG_JOBS` sets the threads (default 2),
//! `BOOTHANG_OUT` a file for the table, `BOOTHANG_CASES` a file of `sector state fill` lines to run instead.
//!
//! The DRAM variants fill all of DRAM before reset, which covers every buffer a failed decompression leaves unfilled.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod boothang_support;

use std::fmt::Write as _;
use std::sync::Mutex;
use std::sync::atomic::{AtomicUsize, Ordering};

use boothang_support::*;
use emu_machine::ScratchFlash;
use emu_testkit::{repo_file, skip_unless};

/// Spans the harness never writes (the Secure R2 area as `ScratchFlash` withholds it).
const WITHHELD: (u32, u32) = (0x15_E478, 0x17_E480);
const APP: std::ops::Range<u32> = 0x3_0000..0x15_F000;
const DATA: std::ops::Range<u32> = 0x15_E000..0x2C_3000;
const END: u32 = 0x2D_0000;

#[derive(Clone, Copy)]
struct Case {
    sector: u32,
    state: &'static str,
    fill: u8,
}

const STATES: [&str; 8] = ["erased", "head", "tail", "erased+crc", "head+crc", "noise1", "noise2", "noise3"];

fn stock() -> Option<ScratchFlash> {
    let image = emu_core::dump::read(repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()?;
    Some(ScratchFlash::new(&image).unwrap())
}

/// `erased`: the whole sector `FF`. `head`: the first half written, the rest `FF`. `tail`: the first half `FF`, the
/// rest as before (an erase cut short). `+crc` also stores the boot CRC-32 of the damaged copy.
fn damage(stock: &ScratchFlash, case: Case) -> Option<ScratchFlash> {
    let at = case.sector;
    let (from, to) = match case.state.trim_end_matches("+crc") {
        "noise1" | "noise2" | "noise3" => (at, at),
        "erased" => (at, at + SECTOR),
        "head" => (at + SECTOR / 2, at + SECTOR),
        _ => (at, at + SECTOR / 2),
    };
    let mut out = stock.clone();
    for (low, high) in [(from, to.min(WITHHELD.0)), (from.max(WITHHELD.1), to)] {
        if low < high {
            out.put(low, &vec![0xFF; (high - low) as usize]).unwrap();
        }
    }
    // `noiseN`: every cell that was 0 reads as 0 or 1 at random (an erase cut while the cells are undefined).
    if let Some(seed) = case.state.strip_prefix("noise") {
        let mut rng = 0x9E37_79B9_7F4A_7C15_u64.wrapping_mul(u64::from(at) + seed.parse::<u64>().unwrap());
        for (low, high) in [(at, (at + SECTOR).min(WITHHELD.0)), (at.max(WITHHELD.1), at + SECTOR)] {
            if low >= high {
                continue;
            }
            let mut bytes = stock.image()[low as usize..high as usize].to_vec();
            for byte in &mut bytes {
                rng ^= rng << 13;
                rng ^= rng >> 7;
                rng ^= rng << 17;
                *byte |= rng as u8;
            }
            out.put(low, &bytes).unwrap();
        }
    }
    let changed = out.image() != stock.image();
    if case.state.ends_with("+crc") {
        out.stamp_boot_crc().unwrap();
    }
    changed.then_some(out)
}

fn cases() -> Vec<Case> {
    if let Ok(path) = std::env::var("BOOTHANG_CASES") {
        return std::fs::read_to_string(path)
            .unwrap()
            .lines()
            .map(|l| {
                let f: Vec<&str> = l.split_whitespace().collect();
                let hex = |s: &str| u32::from_str_radix(s.trim_start_matches("0x"), 16).unwrap();
                let state = STATES.iter().find(|s| **s == f[1]).unwrap();
                Case { sector: hex(f[0]), state, fill: hex(f[2]) as u8 }
            })
            .collect();
    }
    let mut out = Vec::new();
    for sector in (0..END).step_by(SECTOR as usize) {
        let data = DATA.contains(&sector);
        let fills: &[u8] = if data { &[AS_LEFT, 0x00] } else { &[AS_LEFT] };
        for &fill in fills {
            out.extend(["erased", "head", "tail"].map(|state| Case { sector, state, fill }));
        }
        if APP.contains(&sector) {
            for fill in [AS_LEFT, 0x00] {
                out.extend(["erased+crc", "head+crc"].map(|state| Case { sector, state, fill }));
            }
        }
    }
    out
}

fn run(stock: &ScratchFlash, case: Case) -> String {
    let Case { sector, state, fill } = case;
    let Some(image) = damage(stock, case) else {
        return format!("{sector:#08x}\t{state}\t{fill:#04x}\tunchanged\t0\t-\t-\t");
    };
    let (b, mut m) = boot(&image, fill, true);
    let menu = if b.verdict == "boots" && DATA.contains(&sector) { open_menu(&mut m) } else { "-".into() };
    let bad = if b.bad_stream { "bad-stream" } else { "-" };
    format!("{sector:#08x}\t{state}\t{fill:#04x}\t{}\t{}\t{bad}\t{menu}\t{}", b.verdict, b.icount, b.detail)
}

#[test]
#[ignore = "thousands of full boots; needs the dump"]
fn sweep() {
    let stock = skip_unless!(stock());
    for fill in [AS_LEFT, 0x00, 0xFF] {
        let (b, mut m) = boot(&stock, fill, true);
        println!("stock fill {fill:#04x}: {} at {} {} menu {}", b.verdict, b.icount, b.detail, open_menu(&mut m));
        assert_eq!((b.verdict, b.bad_stream), ("boots", false), "the control must boot");
    }
    let list = cases();
    let jobs = std::env::var("BOOTHANG_JOBS").ok().and_then(|s| s.parse().ok()).unwrap_or(2_usize);
    let next = AtomicUsize::new(0);
    let rows = Mutex::new(vec![String::new(); list.len()]);
    let out = std::env::var("BOOTHANG_OUT").ok();
    std::thread::scope(|s| {
        for _ in 0..jobs {
            s.spawn(|| {
                loop {
                    let i = next.fetch_add(1, Ordering::Relaxed);
                    let Some(&case) = list.get(i) else { break };
                    let row = run(&stock, case);
                    let mut rows = rows.lock().unwrap();
                    rows[i] = row;
                    if i.is_multiple_of(40)
                        && let Some(path) = &out
                    {
                        let mut text = String::new();
                        rows.iter().filter(|r| !r.is_empty()).for_each(|r| writeln!(text, "{r}").unwrap());
                        std::fs::write(path, text).unwrap();
                        println!("{i}/{}", list.len());
                    }
                }
            });
        }
    });
    let text = rows.into_inner().unwrap().join("\n");
    match out {
        Some(path) => std::fs::write(path, text + "\n").unwrap(),
        None => println!("{text}"),
    }
}

/// What the stock boot reads with the flash-read routine and the DMA engine: the decompression buffers.
#[test]
#[ignore = "one full boot; needs the dump"]
fn reads() {
    let stock = skip_unless!(stock());
    let (b, mut m) = boot(&stock, AS_LEFT, true);
    println!("stock: {} at {}", b.verdict, b.icount);
    println!("menu: {}", open_menu(&mut m));
    for (from, to, len) in m.flash_reads() {
        println!("flash_read {from:#x} -> {to:#x} +{len:#x}");
    }
    for entry in m.dma_log() {
        println!("dma {entry:?}");
    }
}
