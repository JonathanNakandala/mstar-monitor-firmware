//! Golden tests for the small pure pieces: CRC, DDC framing, the wire engine, the SPI controller.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing, clippy::needless_pass_by_value)]
mod common;

use common::{golden, hex, num, to_hex};
use emu_core::Width;
use emu_devices::crc::crc32_boot;
use emu_devices::ddc::{bank_of, register_address, request};
use emu_devices::ddcwire::{WireConfig, WireEngine, WireMode, repeat_passes_checksum};
use emu_devices::spi_flash::{BASE, SpiFlashController};
use emu_devices::{Device, Region};
use std::sync::Arc;

#[test]
fn crc_matches_python() {
    for line in golden("crc.txt").lines() {
        let (data, want) = line.split_once(' ').unwrap();
        assert_eq!(crc32_boot(&hex(data)), num(want, 16), "{line}");
    }
}

#[test]
fn ddc_framing_and_handles_match_python() {
    for line in golden("ddc.txt").lines() {
        let f: Vec<&str> = line.split(' ').collect();
        if f[0] == "handle" {
            let handle = num(f[1], 16);
            let got = register_address(handle);
            assert_eq!(got.map_or("-".into(), |a| format!("{a:08x}")), f[2], "{line}");
            assert_eq!(got.map_or("-".into(), |a| bank_of(a).to_string()), f[3], "{line}");
        } else {
            assert_eq!(to_hex(&request(&hex(f[0])).unwrap()), f[1], "{line}");
        }
    }
}

#[test]
fn wire_engine_matches_python_without_jitter() {
    let mut engines = std::collections::BTreeMap::new();
    for line in golden("wire.txt").lines() {
        let f: Vec<&str> = line.split(' ').collect();
        if f[0] == "chk" {
            let (seed, data, idx) = (num(f[1], 10) as u8, hex(f[2]), f[3].parse().unwrap());
            assert_eq!(repeat_passes_checksum(seed, &data, idx), Some(f[4] == "1"), "{line}");
            continue;
        }
        let mode = if f[0] == "preloaded" { WireMode::Preloaded } else { WireMode::ByteFed };
        let lat: f64 = f[1].parse().unwrap();
        let e = engines
            .entry((f[0], f[1]))
            .or_insert_with(|| WireEngine::new(WireConfig { mode, latency_us: lat, ..WireConfig::default() }));
        let n: usize = f[2].parse().unwrap();
        let reply: Vec<u8> = (0..n).map(|i| (i * 11 + 5) as u8).collect();
        let length = (f[3] != "-").then(|| f[3].parse().unwrap());
        assert_eq!(to_hex(&e.transmit(&reply, length)), f[4], "{line}");
    }
}

fn replay_spi(name: &str, lag: bool) {
    let flash: Vec<u8> = (0..4096).map(|i| (i * 7 + 3) as u8).collect();
    let mut c = SpiFlashController::new(Arc::from(flash), lag);
    let text = golden(name);
    for line in text.lines() {
        let f: Vec<&str> = line.split(' ').collect();
        match f[0] {
            "w" => c.write(num(f[1], 10), Width::Word, num(f[2], 10)).unwrap(),
            "r" => assert_eq!(c.read(num(f[1], 10), Width::Word).unwrap(), num(f[2], 10), "{name}: {line}"),
            _ => {
                assert_eq!(c.log.len(), f[1].parse::<usize>().unwrap());
                assert_eq!(c.requests(), f[3].parse::<u64>().unwrap());
            }
        }
    }
    let snap = c.snapshot();
    let mut d = SpiFlashController::new(Arc::from(vec![0u8; 4096]), false);
    d.restore(&snap).unwrap();
    assert_eq!(d.snapshot(), snap);
    assert_eq!(d.base().get(), BASE);
}

#[test]
fn spi_controller_matches_python_direct_and_lagging() {
    replay_spi("spi_direct.txt", false);
    replay_spi("spi_lag.txt", true);
}
