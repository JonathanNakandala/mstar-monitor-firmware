//! The DRAM command queues of the effects record. Most scaler registers are written by the menuload engine from a queue
//! the CPU fills in DRAM, so a record of register stores alone misses them; the auto-download tables are fed the same way.
//! Only the CPU's stores into the queues are seen: what the engines then do with them is not modelled.
//!
//! A menuload command is eight bytes: `(register << 16 | value)`, `(mask << 16 | 0x80 << 8 | bank code)`; register
//! `0x2f00` selects the sub-bank of page `0x2f`.

use super::{MAX_VALUES, Reg, hex8};
use serde_json::{Value, json};
use sha2::Digest as _;
use std::collections::BTreeMap;
use std::ops::Range;

/// The queue the Dell application was seen to use (label `0x2ada4e`, seen in emulator runs).
const MENULOAD: Range<u32> = 0x0136_5000..0x0146_5000;
/// The two auto-download buffers, a block each.
const DOWNLOAD: [Range<u32>; 2] = [0x00C0_1000..0x00C0_2000, 0x00CA_5000..0x00CA_6000];

impl Reg {
    pub(super) fn add(&mut self, value: u32, size: u32) {
        self.writes += 1;
        self.last = value;
        if self.values.len() < MAX_VALUES {
            self.values.insert(value);
        } else {
            self.more |= !self.values.contains(&value);
        }
        self.seq.update(value.to_le_bytes());
        self.seq.update([size as u8]);
    }

    pub(super) fn json(&self) -> Value {
        let seq = hex8(self.seq.clone().finalize());
        let values: Vec<u32> = self.values.iter().copied().collect();
        json!({"writes": self.writes, "last": self.last, "values": values, "more": self.more, "seq": seq})
    }
}

#[derive(Default)]
pub(crate) struct Queues {
    first: BTreeMap<u32, u32>,
    sub: u8,
    pub(crate) records: BTreeMap<String, Reg>,
}

impl Queues {
    fn add(&mut self, key: String, value: u32, size: u32) {
        self.records.entry(key).or_default().add(value, size);
    }

    /// One store to DRAM, at its cached address.
    pub(crate) fn store(&mut self, address: u32, size: u32, value: u32) {
        if DOWNLOAD.iter().any(|r| r.contains(&address)) {
            self.add(format!("download/{:#010x}", address & !0xFF), value, size);
        } else if MENULOAD.contains(&address) {
            if size != 4 {
                self.add(format!("menuload/narrow{size}"), value, size);
            } else if address.is_multiple_of(8) {
                self.first.insert(address, value);
            } else if let Some(w0) = self.first.remove(&(address - 4)) {
                self.command(w0, value);
            } else {
                self.add("menuload/unpaired".to_owned(), value, size);
            }
        }
    }

    fn command(&mut self, w0: u32, w1: u32) {
        if (w1 >> 8) & 0xFF != 0x80 {
            self.add(format!("menuload/other/{w0:08x}"), w1, 4);
            return;
        }
        let register = w0 >> 16;
        if register == 0x2F00 {
            self.sub = (w0 & 0xFF) as u8;
        }
        let sub = if register >> 8 == 0x2F { self.sub } else { 0 };
        // The value with its mask, as one number.
        self.add(format!("menuload/bk{:02x}/{register:04x}@{sub:02x}", w1 & 0xFF), w1 & 0xFFFF_0000 | w0 & 0xFFFF, 4);
    }
}
