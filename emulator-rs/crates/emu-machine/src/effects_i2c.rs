//! The I2C writes of the effects record: the master's side of the bit-banged buses, decoded from the pin registers
//! alone, so that a write to an address no device model answers is seen too. Reads are only counted (the slave drives
//! their data). Pins as `emu_devices::gpio_i2c` (settings EEPROM) and `emu_devices::hdmi_edid` (HDMI EDID parts) model
//! them.

use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, BTreeSet};

/// Settings bus: output enable (bit clear drives) and level; clock bit 4, data bit 5.
const OEN: u32 = 0xA000_0840;
const OUT: u32 = 0xA000_0844;
/// HDMI pads: a line is low when its bit is clear in either byte; clock bit 3, data bit 4.
const PADS: [u32; 2] = [0xA000_0900, 0xA000_0908];
/// HDMI bank selects: settings byte bits 2,3 and this byte's bits 0,1.
const SELECT: u32 = 0xA000_0868;
/// Distinct data digests kept per target.
const MAX_DIGESTS: usize = 32;
/// Bytes kept of one transaction (the largest page of the settings part is 128 bytes).
const MAX_BYTES: usize = 600;

#[derive(Default)]
struct Bus {
    scl: bool,
    sda: bool,
    open: bool,
    bits: u8,
    shift: u8,
    bytes: Vec<u8>,
    select: u8,
}

#[derive(Default)]
struct Target {
    count: u64,
    digests: BTreeSet<String>,
}

#[derive(Default)]
pub(crate) struct I2cLog {
    latch: BTreeMap<u32, u8>,
    buses: [Bus; 3],
    targets: BTreeMap<String, Target>,
}

/// The key and data of one finished transaction: the offset width is that of the parts known on the bus (two bytes for
/// the settings EEPROM, one for the HDMI parts); any other address is reported with all its bytes as data.
fn key_of(bus: usize, select: u8, bytes: &[u8]) -> Option<(String, &[u8])> {
    let (&address, rest) = bytes.split_first()?;
    let name = if bus == 0 { "settings".to_owned() } else { format!("hdmi{bus}.bank{select}") };
    if address & 1 == 1 {
        return Some((format!("{name}/{address:#04x}/read"), &[]));
    }
    let width = match (bus, address) {
        (0, 0xA0 | 0xA2) => 2,
        (1 | 2, 0xA0) => 1,
        _ => 0,
    };
    if rest.len() <= width {
        // An address poll or a pointer set: nothing is stored.
        return Some((format!("{name}/{address:#04x}/pointer"), &[]));
    }
    let (offset, data) = rest.split_at(width);
    let offset = offset.iter().fold(0u32, |a, &b| a << 8 | u32::from(b));
    let at = if width == 0 { "raw".to_owned() } else { format!("{offset:#06x}") };
    Some((format!("{name}/{address:#04x}/write@{at}+{}", data.len()), data))
}

fn add(targets: &mut BTreeMap<String, Target>, bus: usize, select: u8, bytes: &[u8]) {
    let Some((key, data)) = key_of(bus, select, bytes) else { return };
    let t = targets.entry(key).or_default();
    t.count += 1;
    if !data.is_empty() && t.digests.len() < MAX_DIGESTS {
        t.digests.insert(super::short(data));
    }
}

impl I2cLog {
    fn get(&self, address: u32) -> u8 {
        self.latch.get(&address).copied().unwrap_or(0)
    }

    fn levels(&self, bus: usize) -> (bool, bool) {
        if bus == 0 {
            let (oen, out) = (self.get(OEN), self.get(OUT));
            let line = |m: u8| oen & m != 0 || out & m != 0;
            (line(0x10), line(0x20))
        } else {
            let base = PADS.get(bus - 1).copied().unwrap_or(OEN);
            let both = self.get(base) & self.get(base + 1);
            (both & 0x08 != 0, both & 0x10 != 0)
        }
    }

    /// One store to register space.
    pub(crate) fn store(&mut self, address: u32, size: u32, value: u32) {
        let mut touched = [false; 3];
        for i in 0..size.min(4) {
            let at = address + i;
            let bus = match at {
                OEN | OUT => Some(0),
                SELECT => None,
                _ => match PADS.iter().position(|&p| at == p || at == p + 1) {
                    Some(n) => Some(n + 1),
                    None => continue,
                },
            };
            self.latch.insert(at, (value >> (8 * i)) as u8);
            if let Some(t) = bus.and_then(|b| touched.get_mut(b)) {
                *t = true;
            }
        }
        for (n, _) in touched.iter().enumerate().filter(|(_, t)| **t) {
            self.step(n);
        }
    }

    fn step(&mut self, n: usize) {
        let (scl, sda) = self.levels(n);
        let select = ((self.get(OEN) >> 2) & 3) | ((self.get(SELECT) & 3) << 2);
        let Self { buses, targets, .. } = self;
        let Some(b) = buses.get_mut(n) else { return };
        if b.scl && scl && b.sda != sda {
            // Start (data falls) or stop (data rises) while the clock is high.
            if b.open {
                add(targets, n, b.select, &b.bytes);
            }
            b.open = !sda;
            b.bytes.clear();
            (b.bits, b.shift, b.select) = (0, 0, select);
        } else if b.open && !b.scl && scl {
            if b.bits == 8 {
                b.bits = 0; // the acknowledge clock
            } else {
                b.shift = b.shift << 1 | u8::from(sda);
                b.bits += 1;
                if b.bits == 8 && b.bytes.len() < MAX_BYTES {
                    b.bytes.push(b.shift);
                }
            }
        }
        (b.scl, b.sda) = (scl, sda);
    }

    /// Target -> how often and the digests of the data sent. A transaction still open counts as it stands.
    pub(crate) fn json(&self) -> Value {
        let mut all: BTreeMap<String, Target> = self
            .targets
            .iter()
            .map(|(k, t)| (k.clone(), Target { count: t.count, digests: t.digests.clone() }))
            .collect();
        for (n, b) in self.buses.iter().enumerate().filter(|(_, b)| b.open) {
            add(&mut all, n, b.select, &b.bytes);
        }
        let out: Map<String, Value> =
            all.into_iter().map(|(k, t)| (k, json!({"writes": t.count, "data": t.digests}))).collect();
        Value::Object(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Drives the settings bus as a master: start, the bytes with their acknowledge clocks, stop.
    fn send(log: &mut I2cLog, bytes: &[u8]) {
        let mut pins = |scl: bool, sda: bool| log.store(OUT, 1, u32::from(scl) << 4 | u32::from(sda) << 5);
        for (scl, sda) in [(false, true), (true, true), (true, false), (false, false)] {
            pins(scl, sda);
        }
        for &byte in bytes {
            for bit in (0..8).rev().map(|i| byte >> i & 1 == 1).chain([true]) {
                pins(false, bit);
                pins(true, bit);
                pins(false, bit);
            }
        }
        for (scl, sda) in [(false, false), (true, false), (true, true)] {
            pins(scl, sda);
        }
    }

    #[test]
    fn a_write_is_keyed_by_address_offset_and_length_and_a_pointer_set_is_not_a_write() {
        let mut log = I2cLog::default();
        send(&mut log, &[0xA2, 0xFF, 0x00, 1, 2]);
        send(&mut log, &[0xA0, 0x0C, 0x00]);
        send(&mut log, &[0x92, 0x6F, 0x80]);
        let keys: Vec<String> = log.json().as_object().unwrap().keys().cloned().collect();
        assert_eq!(keys, ["settings/0x92/write@raw+2", "settings/0xa0/pointer", "settings/0xa2/write@0xff00+2"]);
    }
}
