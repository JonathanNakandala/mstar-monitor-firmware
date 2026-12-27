//! An opt-in model of a stable 3840x2160 60 Hz `DisplayPort` input on port 1 (receiver 1).
//!
//! It is an overlay on the plain register file, not a window: byte address -> value read back. A write to one of
//! these bytes is still accepted by the latch but does not change what is read. The register layer calls
//! [`SignalOverlay::apply`] on a latch read. Nothing happens until [`SignalOverlay::attach`] is called, so the default
//! boot is unchanged. What a real 4K60 source puts into the capture counters is [U] for the h period and the status
//! byte; the values are the smallest that make the firmware's own checks pass, not measurements.

use std::collections::BTreeMap;

/// Evidence tag of a row.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tag {
    /// Confirmed in the code or by a run.
    C,
    /// Inferred.
    I,
    /// Unknown (the value is the smallest that satisfies the firmware).
    U,
}

/// One modelled byte (16-bit registers are two rows).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Row {
    /// RIU byte address.
    pub address: u32,
    /// Value read back.
    pub value: u8,
    /// Evidence tag.
    pub tag: Tag,
    /// What it is.
    pub what: &'static str,
}

/// A row definition: a byte or a little-endian 16-bit register.
enum Def {
    Byte(u32, u8, Tag, &'static str),
    Half(u32, u16, Tag, &'static str),
}

use Def::{Byte, Half};
use Tag::{C, I};

const DEFS: &[Def] = &[
    Byte(
        0xA000_2588,
        0x04,
        C,
        "rx1 DP video valid, bit 2 (poller 0x213f74 via 0x21400c; record 0x487af0+0x70*R +0x11 goes 0 -> 5)",
    ),
    Byte(0xA02C_1A81, 0x04, C, "rx1 lane count 4 (dp_lanes_trained 0x2168aa); gates the V total read"),
    Half(0xA02C_185C, 0x7777, C, "rx1 lane lock nibbles, all four lanes (0x2168aa); meaning I"),
    Byte(0xA02C_1A80, 0x14, I, "rx1 link rate code x27 (0x14 = HBR2 [I]); 0x2157bf uses it for the pixel clock [C]"),
    Byte(0xA02C_3CC0, 0xCD, C, "rx1 MSA Mvid low (0x216800 via 0x2117e7)"),
    Byte(0xA02C_3CC1, 0x8C, C, "rx1 MSA Mvid mid"),
    Byte(0xA02C_3CC4, 0x00, C, "rx1 MSA Mvid high (Mvid = 36045)"),
    Byte(0xA02C_3CC8, 0x00, C, "rx1 MSA Nvid low"),
    Byte(0xA02C_3CC9, 0x80, C, "rx1 MSA Nvid mid"),
    Byte(0xA02C_3CCC, 0x00, C, "rx1 MSA Nvid high (Nvid = 32768; pixel clock 594 MHz = 4400 x 2250 x 60)"),
    Half(0xA02C_3CD0, 4400, C, "rx1 MSA htotal (rate maths needs it non-zero; 0x2132be)"),
    Half(0xA02C_3CD4, 2250, C, "rx1 MSA vtotal"),
    Half(0xA02C_3CD8, 3840, I, "rx1 MSA active width (stored, no comparison seen)"),
    Half(0xA02C_3CDC, 2160, I, "rx1 MSA active height (stored, no comparison seen)"),
    Byte(
        0xA026_0879,
        0x00,
        I,
        "capture status bits 1:0 = 0 (+0x3d); only stability is checked [C]; a real source is [U]",
    ),
    Half(
        0xA026_0880,
        0x8200,
        C,
        "capture h period: 0x200 with bit 15 (1/8 unit flag) -> 64; format [C], real value [U]",
    ),
    Half(0xA026_087C, 2250, C, "capture v total, 13 bits (status bit 8 clears)"),
    Half(0xA026_0848, 0, C, "capture v start"),
    Half(0xA026_084C, 0, C, "capture h start"),
    Half(0xA026_0850, 2159, C, "capture v end (height 2160)"),
    Half(
        0xA026_0854,
        959,
        C,
        "capture h end (x4 pixel factor = 3840; 3839 gives width 15360 and an unsupported stream)",
    ),
    Byte(
        0xA026_0840,
        0x02,
        C,
        "capture engine status: bit 1 set, bit 3 clear, polled by port_wait_status_bits 0x23ecf5",
    ),
];

/// The rows of the `DisplayPort` 4K60 model, in the Python order (16-bit registers expand low byte then high byte).
#[must_use]
pub fn displayport_4k60() -> Vec<Row> {
    let mut rows = Vec::new();
    for d in DEFS {
        match *d {
            Byte(address, value, tag, what) => rows.push(Row { address, value, tag, what }),
            Half(address, value, tag, what) => {
                rows.push(Row { address, value: value as u8, tag, what });
                rows.push(Row { address: address + 1, value: (value >> 8) as u8, tag, what });
            }
        }
    }
    rows
}

/// Byte-address overlay on the latch. Empty means no signal.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SignalOverlay {
    bytes: BTreeMap<u32, u8>,
}

impl SignalOverlay {
    /// No signal.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Turns the model on with `rows` (cable-detect registers 0xA0000870 bit 5 and 0xA000090C bit 0 stay 0, which the
    /// firmware reads as "cable present" [C]).
    pub fn attach(&mut self, rows: &[Row]) {
        self.bytes = rows.iter().map(|r| (r.address, r.value)).collect();
    }

    /// Turns the model off.
    pub fn detach(&mut self) {
        self.bytes.clear();
    }

    /// True if any byte is overlaid.
    #[must_use]
    pub fn is_attached(&self) -> bool {
        !self.bytes.is_empty()
    }

    /// `latched` (the value the plain latch gave for `size` bytes at `address`) with the overlaid bytes substituted.
    #[must_use]
    pub fn apply(&self, address: u32, size: u32, latched: u32) -> u32 {
        (0..size).fold(latched, |value, i| match self.bytes.get(&(address + i)) {
            Some(b) => value & !(0xFF << (8 * i)) | u32::from(*b) << (8 * i),
            None => value,
        })
    }

    /// Overlaid bytes in address order (state hash, snapshot).
    pub fn iter(&self) -> impl Iterator<Item = (u32, u8)> + '_ {
        self.bytes.iter().map(|(a, b)| (*a, *b))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rows_expand_16_bit_registers_low_then_high() {
        let rows = displayport_4k60();
        let at = |a: u32| rows.iter().find(|r| r.address == a).map(|r| r.value);
        assert_eq!(at(0xA026_0880), Some(0x00));
        assert_eq!(at(0xA026_0881), Some(0x82));
        assert_eq!(at(0xA02C_3CD0), Some(4400u16 as u8));
        assert_eq!(at(0xA02C_3CD1), Some((4400u16 >> 8) as u8));
        assert_eq!(rows.len(), 11 + 11 * 2);
    }

    #[test]
    fn overlay_substitutes_only_modelled_bytes() {
        let mut s = SignalOverlay::new();
        assert_eq!(s.apply(0xA026_0880, 2, 0x1234), 0x1234);
        s.attach(&displayport_4k60());
        assert!(s.is_attached());
        assert_eq!(s.apply(0xA026_0880, 2, 0x1234), 0x8200);
        assert_eq!(s.apply(0xA026_0880, 4, 0xAABB_1234), 0xAABB_8200);
        assert_eq!(s.apply(0xA000_0000, 4, 7), 7);
        s.detach();
        assert!(!s.is_attached());
    }
}
