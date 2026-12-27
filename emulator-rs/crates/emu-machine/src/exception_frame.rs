//! The frame the firmware's exception stubs build, read from memory for crash reports.
//! Read only; nothing here changes a run.

use crate::machine::Machine;
use std::fmt::Write;

/// Bytes of one frame.
pub const EXCEPTION_FRAME_SIZE: u32 = 0x11c;
/// Vector numbers that have a stub.
const VECTORS: std::ops::RangeInclusive<u32> = 2..=14;
/// How far above `r1` frames are looked for, halved until the range is readable.
const SEARCH: u32 = 0x4000;

/// One saved frame.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ExceptionFrame {
    /// Where the frame starts.
    pub at: u32,
    /// `r0` to `r31` at the exception (`r[1]` is the interrupted stack pointer).
    pub r: [u32; 32],
    /// The SPRs `0x2803`, `0x2802`, `0x2801`.
    pub spr: [u32; 3],
    /// Vector number.
    pub vector: u32,
    /// Saved status register.
    pub esr: u32,
    /// Saved program counter.
    pub epcr: u32,
    /// Saved effective address (meaningful for memory faults).
    pub eear: u32,
}

impl ExceptionFrame {
    /// The frame that starts at `at`, if `bytes` there look like one: slot 0 is 0, slot 1 is `at + 0x11c` and the
    /// vector number has a stub.
    #[must_use]
    pub fn decode(at: u32, bytes: &[u8]) -> Option<Self> {
        let words = bytes.get(..EXCEPTION_FRAME_SIZE as usize)?.as_chunks::<4>().0;
        let word = |offset: usize| words.get(offset / 4).map(|w| u32::from_le_bytes(*w));
        let vector = word(0x8c)?;
        if word(0)? != 0 || word(4)? != at.wrapping_add(EXCEPTION_FRAME_SIZE) || !VECTORS.contains(&vector) {
            return None;
        }
        let mut r = [0; 32];
        for (i, reg) in r.iter_mut().enumerate() {
            *reg = word(4 * i)?;
        }
        let spr = [word(0x80)?, word(0x84)?, word(0x88)?];
        Some(Self { at, r, spr, vector, esr: word(0x90)?, epcr: word(0x94)?, eear: word(0x98)? })
    }

    /// The `OpenRISC` name of the vector.
    #[must_use]
    pub fn name(&self) -> &'static str {
        match self.vector {
            2 => "bus error",
            3 => "data page fault",
            4 => "instruction page fault",
            5 => "tick timer",
            6 => "alignment",
            7 => "illegal instruction",
            8 => "external interrupt",
            9 => "data TLB miss",
            10 => "instruction TLB miss",
            11 => "range",
            12 => "system call",
            13 => "floating point",
            14 => "trap",
            _ => "unknown",
        }
    }

    /// The frame as report text.
    #[must_use]
    pub fn text(&self) -> String {
        let mut out = format!(
            "exception frame at {:#010x}: vector {} ({})\n  EPCR {:#010x}  EEAR {:#010x}  ESR {:#010x}\n  \
             SPR 2801 {:#010x}  2802 {:#010x}  2803 {:#010x}\n",
            self.at,
            self.vector,
            self.name(),
            self.epcr,
            self.eear,
            self.esr,
            self.spr[2],
            self.spr[1],
            self.spr[0],
        );
        for (i, row) in self.r.as_chunks::<4>().0.iter().enumerate() {
            let cells: Vec<String> =
                row.iter().enumerate().map(|(j, v)| format!("r{:<2} {v:#010x}", i * 4 + j)).collect();
            let _ = writeln!(out, "  {}", cells.join("  "));
        }
        out
    }
}

impl Machine {
    /// Frames on the stack from `r1` up, innermost first. Found by shape, so a dead one left in unused stack space can
    /// show up.
    #[must_use]
    pub fn exception_frames(&self) -> Vec<ExceptionFrame> {
        let sp = self.cpu.r[1] & !3;
        let mut len = SEARCH;
        let bytes = loop {
            if let Ok(b) = self.read_memory(sp, len as usize) {
                break b;
            }
            len /= 2;
            if len < EXCEPTION_FRAME_SIZE {
                return Vec::new();
            }
        };
        (0..bytes.len())
            .step_by(4)
            .filter_map(|off| ExceptionFrame::decode(sp.wrapping_add(off as u32), bytes.get(off..)?))
            .take(4)
            .collect()
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::indexing_slicing)]
    use super::{EXCEPTION_FRAME_SIZE, ExceptionFrame};

    fn frame(at: u32, vector: u32) -> Vec<u8> {
        let mut words: Vec<u32> = (0..EXCEPTION_FRAME_SIZE / 4).map(|i| 0x100 + i).collect();
        words[0] = 0;
        words[1] = at + EXCEPTION_FRAME_SIZE;
        words[0x8c / 4] = vector;
        words.iter().flat_map(|w| w.to_le_bytes()).collect()
    }

    #[test]
    fn a_frame_is_decoded_by_offset() {
        let f = ExceptionFrame::decode(0x50_0000, &frame(0x50_0000, 6)).unwrap();
        assert_eq!((f.vector, f.name(), f.r[1], f.r[9]), (6, "alignment", 0x50_011c, 0x109));
        assert_eq!((f.spr, f.esr, f.epcr, f.eear), ([0x120, 0x121, 0x122], 0x124, 0x125, 0x126));
        assert!(f.text().contains("vector 6 (alignment)"));
    }

    #[test]
    fn other_memory_is_not_a_frame() {
        assert!(ExceptionFrame::decode(0x50_0004, &frame(0x50_0000, 6)).is_none());
        assert!(ExceptionFrame::decode(0x50_0000, &frame(0x50_0000, 15)).is_none());
        assert!(ExceptionFrame::decode(0, &[0; 0x11c]).is_none());
    }
}
