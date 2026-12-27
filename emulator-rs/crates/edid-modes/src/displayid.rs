//! The `DisplayID` extension block (tag 0x70): detailed timings of types I and II (1.x) and VII (2.0), and tiling.

use crate::bytes::{at, le16};
use crate::mode::Mode;

/// What a `DisplayID` section says.
#[derive(Clone, Debug, Default)]
pub struct DisplayId {
    /// Modes of its detailed timing blocks.
    pub modes: Vec<Mode>,
    /// Tiles across and down, and the size of one tile.
    pub tiled: Option<((u32, u32), (u32, u32))>,
    /// Data blocks not expanded (tags).
    pub undecoded: Vec<String>,
}

fn detailed(d: &[u8], clock_unit_khz: u32) -> Mode {
    let clock = (u32::from(at(d, 0)) | u32::from(at(d, 1)) << 8 | u32::from(at(d, 2)) << 16) + 1;
    let n = |i| le16(d, i) + 1;
    let active = (n(4), n(12));
    let total = (active.0 + n(6), active.1 + n(14));
    Mode::detailed(active, total, clock * clock_unit_khz, at(d, 3) & 0x10 != 0, "displayid")
}

/// Type II: 11 bytes, sizes in character cells of 8 pixels, 10 kHz clock.
fn detailed_short(d: &[u8]) -> Mode {
    let clock = (u32::from(at(d, 0)) | u32::from(at(d, 1)) << 8 | u32::from(at(d, 2)) << 16) + 1;
    let active = (((u32::from(at(d, 4)) | u32::from(at(d, 5) & 1) << 8) + 1) * 8, (le16(d, 7) & 0x0FFF) + 1);
    let total = (active.0 + (u32::from(at(d, 5) >> 1) + 1) * 8, active.1 + u32::from(at(d, 9)) + 1);
    Mode::detailed(active, total, clock * 10, at(d, 3) & 0x10 != 0, "displayid")
}

impl DisplayId {
    /// Adds one extension block.
    pub fn block(&mut self, data: &[u8]) {
        let end = (5 + usize::from(at(data, 2))).min(126);
        let mut i = 5;
        while i + 3 <= end {
            let (tag, rev, n) = (at(data, i), at(data, i + 1), usize::from(at(data, i + 2)));
            if tag == 0 && rev == 0 && n == 0 {
                break;
            }
            let Some(p) = data.get(i + 3..i + 3 + n) else { break };
            match tag {
                0x03 | 0x22 => {
                    let unit = if tag == 0x03 { 10 } else { 1 };
                    self.modes.extend(p.as_chunks::<20>().0.iter().map(|d| detailed(d, unit)));
                }
                0x04 => self.modes.extend(p.as_chunks::<11>().0.iter().map(|d| detailed_short(d))),
                0x12 | 0x28 => {
                    let tiles = (
                        u32::from((at(p, 3) >> 6) << 4 | at(p, 1) >> 4) + 1,
                        u32::from(((at(p, 3) >> 4) & 3) << 4 | at(p, 1) & 15) + 1,
                    );
                    self.tiled = Some((tiles, (le16(p, 4) + 1, le16(p, 6) + 1)));
                }
                t => self.undecoded.push(format!("DisplayID block {t:#04x}")),
            }
            i += 3 + n;
        }
    }
}
