//! Replays the Python bit-banged GPIO/EEPROM access trace (`golden/gpio_eeprom_trace.txt`): about 12,000 register
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing, clippy::needless_pass_by_value)]
//! accesses of a master writing and reading the part (start, stop, acknowledge, page wrap, second block, foreign
//! control byte, a read past the end, a cut-off transaction). Every read must equal Python's value.
mod common;

use common::{golden, num};
use emu_bus::Region;
use emu_core::Width;
use emu_devices::Device;
use emu_devices::gpio_i2c::GpioI2c;

fn width(n: &str) -> Width {
    Width::from_bytes(n.parse().unwrap()).unwrap()
}

#[test]
fn gpio_eeprom_trace_and_summary_match_python() {
    let mut port = GpioI2c::default();
    let trace = golden("gpio_eeprom_trace.txt");
    for (i, line) in trace.lines().enumerate() {
        let f: Vec<&str> = line.split(' ').collect();
        let (off, w, v) = (num(f[1], 10), width(f[2]), num(f[3], 10));
        if f[0] == "w" {
            port.write(off, w, v).unwrap();
        } else {
            assert_eq!(port.read(off, w).unwrap(), v, "line {i}: {line}");
        }
    }
    let summary = golden("gpio_eeprom_summary.json");
    let slave = port.slave();
    assert!(summary.contains(&format!("\"reads\": {}", slave.reads)));
    assert!(summary.contains(&format!("\"address_errors\": {}", slave.address_errors)));
    assert_eq!(slave.writes.len(), 4);
    assert_eq!(slave.writes.first().map(|(o, d)| (*o, d.clone())), Some((0x0C00, vec![0x27, 1, 2, 3])));
    assert!(summary.contains(&format!("\"pending_data_sha\": {}", crc32fast_free(slave.data()))));
}

/// zlib CRC-32, bitwise.
fn crc32fast_free(data: &[u8]) -> u32 {
    let mut c = 0xFFFF_FFFFu32;
    for &b in data {
        c ^= u32::from(b);
        for _ in 0..8 {
            c = if c & 1 != 0 { (c >> 1) ^ 0xEDB8_8320 } else { c >> 1 };
        }
    }
    !c
}

#[test]
fn snapshot_in_the_middle_of_a_transaction_resumes_identically() {
    let trace = golden("gpio_eeprom_trace.txt");
    let lines: Vec<&str> = trace.lines().collect();
    for cut in [37, 1001, 5003, lines.len() - 20] {
        let (mut a, mut b) = (GpioI2c::default(), GpioI2c::default());
        for line in lines.iter().take(cut) {
            apply(&mut a, line);
        }
        b.restore(&a.snapshot()).unwrap();
        assert_eq!(a.snapshot(), b.snapshot());
        for line in lines.iter().skip(cut) {
            let (x, y) = (apply(&mut a, line), apply(&mut b, line));
            assert_eq!(x, y, "{line}");
        }
        assert_eq!(a.snapshot(), b.snapshot());
    }
    assert!(GpioI2c::default().restore(&[1, 2, 3]).is_err());
}

fn apply(port: &mut GpioI2c, line: &str) -> Option<u32> {
    let f: Vec<&str> = line.split(' ').collect();
    let (off, w, v) = (num(f[1], 10), width(f[2]), num(f[3], 10));
    if f[0] == "w" {
        port.write(off, w, v).unwrap();
        None
    } else {
        Some(port.read(off, w).unwrap())
    }
}
