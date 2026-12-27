//! What the firmware's input records say: the UI state byte, the four port records and the two HDMI software records.
//! Addresses are the application's RAM labels.

use emu_machine::Machine;
use serde_json::{Value, json};

/// UI state byte.
pub const UI_STATE: u32 = 0x46_E088;
/// Port records: four of 0x60 bytes; state at +8, flags at +0x1c, vertical rate at +0x22 (600 = 60.0 Hz).
pub const PORT_RECORDS: u32 = 0x3B_EF14;
/// HDMI software records: two of 0x7c bytes; kind at +0, monitor-step flag at +0x4b.
pub const HDMI_RECORDS: u32 = 0x48_82DC;

/// One port record.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PortRecord {
    pub index: u32,
    pub state: u32,
    pub flags_1c: u32,
    pub rate: u32,
}

/// One HDMI software record.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct HdmiRecord {
    pub rx: u32,
    pub kind: u32,
    pub flag_4b: u32,
}

fn word(m: &Machine, addr: u32) -> u32 {
    m.read_memory(addr, 4).ok().and_then(|b| <[u8; 4]>::try_from(b).ok()).map_or(0, u32::from_le_bytes)
}

fn byte(m: &Machine, addr: u32) -> u32 {
    m.read_memory(addr, 1).ok().and_then(|b| b.first().copied()).map_or(0, u32::from)
}

/// The UI state byte.
pub fn ui_state(m: &Machine) -> u8 {
    u8::try_from(byte(m, UI_STATE)).unwrap_or(0)
}

/// The four port records.
pub fn ports(m: &Machine) -> Vec<PortRecord> {
    (0..4)
        .map(|index| {
            let base = PORT_RECORDS + 0x60 * index;
            PortRecord {
                index,
                state: word(m, base + 8),
                flags_1c: word(m, base + 0x1C),
                rate: word(m, base + 0x22) & 0xFFFF,
            }
        })
        .collect()
}

/// The two HDMI software records.
pub fn hdmi(m: &Machine) -> Vec<HdmiRecord> {
    (0..2)
        .map(|rx| {
            let base = HDMI_RECORDS + 0x7C * rx;
            HdmiRecord { rx, kind: byte(m, base), flag_4b: byte(m, base + 0x4B) }
        })
        .collect()
}

impl PortRecord {
    pub fn json(&self) -> Value {
        json!({"index": self.index, "state": self.state, "flags_1c": self.flags_1c, "rate": self.rate})
    }

    pub fn text(&self) -> String {
        format!("port index={} state={} flags_1c={:#x} rate={}", self.index, self.state, self.flags_1c, self.rate)
    }
}

impl HdmiRecord {
    pub fn json(&self) -> Value {
        json!({"rx": self.rx, "kind": self.kind, "flag_4b": self.flag_4b})
    }

    pub fn text(&self) -> String {
        format!("hdmi rx={} kind={} flag_4b={}", self.rx, self.kind, self.flag_4b)
    }
}
