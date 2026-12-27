//! Shared helpers of the serial tests: a code image from (address, bytes) pieces and a running helper.
#![allow(dead_code, clippy::unwrap_used)]

use emu_i8051::{Cpu8051, Port, SerialConfig};

pub(crate) fn image(parts: &[(usize, &[u8])]) -> Vec<u8> {
    let mut v = vec![0u8; 0x200];
    for (at, bytes) in parts {
        v[*at..*at + bytes.len()].copy_from_slice(bytes);
    }
    v
}

/// A core with the serial model on (default config) running `parts`.
pub(crate) fn serial_cpu(parts: &[(usize, &[u8])]) -> Cpu8051 {
    let mut c = Cpu8051::new(vec![image(parts)]);
    c.enable_serial(SerialConfig::default());
    c
}

/// Runs until `pc == stop` (at most `limit` instructions) and returns the instruction count.
pub(crate) fn run_to(c: &mut Cpu8051, stop: u16, limit: u64) -> u64 {
    c.run_until(limit, &[stop]).unwrap();
    assert_eq!(c.pc, stop, "did not reach {stop:#x} in {limit} instructions");
    c.icount
}

pub(crate) fn first_tx(c: &Cpu8051, port: Port) -> emu_i8051::TxRecord {
    c.serial_tx(port)[0]
}
