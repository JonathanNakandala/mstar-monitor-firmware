//! The scaler's picture statistics of the Dell UP2718Q as registers: what the hardware would report about the frame on
//! screen, set by the host, read by the firmware. Opt-in (the virtual panel's closed loop adds it as a port).
//!
//! All registers are in XC bank 0x102F, where a byte at offset 0 selects the sub-bank; register `r` of the selected
//! sub-bank is the byte at `BASE + 2 * r - (r & 1)`. The model claims a register only while its sub-bank is selected,
//! so the same addresses under any other sub-bank stay with the register table, whose latch keeps a copy per sub-bank
//! (`emu_bus::XcLatch`; the select byte reaches it through the port). The local-dimming registers (sub-bank 0x2E) are
//! plain latched registers there. The addresses are what the firmware's own readers form [C: run-time listing 0x20a75e, 0x24de50, 0x2dab87, 0x245128, 0x24bb1b]:
//!
//! | sub-bank | registers | contents |
//! |---|---|---|
//! | 0x00 | 0x20..0x23, ack 0x24..0x27 | interrupt status; bit 4 is the event that runs `ld_tick` (vsync [I]) |
//! | 0x1A | 0x16..0x19 | maximum, minimum, maximum, minimum (two windows) |
//! | 0x22 | 0x1C bits 7:6, 0xF8 | hardware frame count; the adaptive steps' enable byte (watched, host may force) |
//! | 0x1C, 0x23 | 0xF5, 0xFD, 0x83 | busy bits of the table loads the statistics steps start: read idle [I], code 0x24a3b2, 0x24a642 and 0x24aab0 wait for them |
//! | 0x55, 0x9A | 0x30, 0x34, 0x60..0xDF | a total [U], the luma sum halved [C], 32 luma histogram bins |
//!
//! Units: the histogram holds pixel counts, 32 bins of 8 codes [I: the firmware's test-picture profile adds up to
//! about 3840x2160]; the luma sum register is half the sum of the 8-bit lumas [C: the firmware computes
//! `2 * sum / width / height`]. The total at 0x30 is unknown [U]; the model writes the pixel count.

use emu_bus::MmioPort;
use emu_core::EmuResult;
use std::cell::RefCell;
use std::rc::Rc;

/// CPU address of the sub-bank select (register 0 of bank 0x102F).
pub const BASE: u32 = 0xA020_5E00;
/// The interrupt status bit that runs `ld_tick`.
pub const VSYNC_BIT: u8 = 0x10;

/// One frame's statistics.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Frame {
    /// Pixels per 8-code luma bin.
    pub histogram: [u32; 32],
    /// Sum of the 8-bit lumas.
    pub luma_sum: u64,
    /// Pixels.
    pub pixels: u32,
    /// Largest luma.
    pub max: u8,
    /// Smallest luma.
    pub min: u8,
}

/// The block's state.
#[derive(Debug, Default)]
pub struct PictureStats {
    select: u8,
    frame: Frame,
    count: u8,
    pending: u8,
    /// Bits forced into sub-bank 0x22 register 0xF8 (0 = the firmware's own value).
    pub forced_enable: u8,
    enable: u8,
    ack: u32,
    /// Acknowledges of the vsync bit.
    pub acks: u64,
    /// Reads of a histogram bin.
    pub histogram_reads: u64,
    /// Distinct values the firmware wrote to the enable byte (sub-bank 0x22 register 0xF8), oldest first.
    pub enable_writes: Vec<u8>,
}

/// The shared handle the host keeps.
pub type Shared = Rc<RefCell<PictureStats>>;

impl PictureStats {
    /// A new frame: its statistics, and the frame count moves on.
    pub fn publish(&mut self, frame: Frame) {
        self.frame = frame;
        self.count = self.count.wrapping_add(1);
    }

    /// The vertical-sync status bit becomes pending.
    pub fn vsync(&mut self) {
        self.pending |= VSYNC_BIT;
    }

    /// Whether the firmware still has to acknowledge the vsync.
    #[must_use]
    pub fn vsync_pending(&self) -> bool {
        self.pending & VSYNC_BIT != 0
    }

    fn word(&self, r: u32) -> Option<u32> {
        match (self.select, r) {
            (0x55 | 0x9A, 0x30..=0x33) => Some(self.frame.pixels),
            (0x55 | 0x9A, 0x34..=0x37) => Some(u32::try_from(self.frame.luma_sum / 2).unwrap_or(u32::MAX)),
            (0x55 | 0x9A, 0x60..=0xDF) => self.frame.histogram.get((r as usize - 0x60) / 4).copied(),
            _ => None,
        }
    }

    /// Register `r` of the selected sub-bank, if the model serves it.
    fn get(&self, r: u32) -> Option<u8> {
        if let Some(word) = self.word(r) {
            return Some((word >> (8 * (r & 3))) as u8);
        }
        match (self.select, r) {
            (0x00, 0x20) => Some(self.pending),
            (0x00, 0x24..=0x27) => Some((self.ack >> (8 * (r - 0x24))) as u8),
            (0x1A, 0x16 | 0x18) => Some(self.frame.max),
            (0x1A, 0x17 | 0x19) => Some(self.frame.min),
            (0x22, 0x1C) => Some((self.count & 3) << 6),
            (0x22, 0xF8) => Some(self.enable | self.forced_enable),
            // Nothing else pending; the busy bits read idle.
            (0x00, 0x21..=0x23) | (0x1C, 0xF5 | 0xFD) | (0x23, 0x83) => Some(0),
            _ => None,
        }
    }

    fn set(&mut self, r: u32, value: u8) {
        match (self.select, r) {
            (0x00, 0x24) => {
                if value & self.pending & VSYNC_BIT != 0 {
                    self.acks += 1;
                }
                self.pending &= !value;
                self.ack = u32::from(value);
            }
            (0x22, 0xF8) => {
                self.enable = value;
                if self.enable_writes.last() != Some(&value) {
                    self.enable_writes.push(value);
                }
            }
            // The rest is what the hardware reports: a write changes nothing here.
            _ => {}
        }
    }
}

/// The register at byte offset `off` of the bank (odd registers sit one byte below the next word).
fn register(off: u32) -> Option<u32> {
    match off & 3 {
        0 => Some(off / 2),
        1 => Some(off.div_ceil(2)),
        _ => None,
    }
}

/// [`PictureStats`] on the register file.
pub struct PictureStatsPort(pub Shared);

impl MmioPort for PictureStatsPort {
    fn owns(&self, addr: u32) -> bool {
        let Some(off) = addr.checked_sub(BASE).filter(|o| *o < 0x200) else { return false };
        off == 0 || register(off).is_some_and(|r| self.0.borrow().get(r).is_some())
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let off = addr.wrapping_sub(BASE);
        let mut s = self.0.borrow_mut();
        let mut value = 0;
        for i in 0..size.min(4) {
            let at = off + i;
            let byte = if at == 0 { Some(s.select) } else { register(at).and_then(|r| s.get(r)) };
            value |= u32::from(byte.unwrap_or(0)) << (8 * i);
        }
        if matches!(s.select, 0x55 | 0x9A) && (0xC0..0x1C0).contains(&off) {
            s.histogram_reads += 1;
        }
        Ok(value)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let off = addr.wrapping_sub(BASE);
        let mut s = self.0.borrow_mut();
        for i in 0..size.min(4) {
            let byte = (value >> (8 * i)) as u8;
            if off + i == 0 {
                s.select = byte;
            } else if let Some(r) = register(off + i) {
                s.set(r, byte);
            }
        }
        Ok(())
    }

    fn label(&self) -> &'static str {
        "picture statistics (host model)"
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(r: u32) -> u32 {
        BASE + 2 * r - (r & 1)
    }

    #[test]
    fn registers_answer_only_under_their_sub_bank() {
        let shared = Shared::default();
        let mut port = PictureStatsPort(Rc::clone(&shared));
        let mut frame = Frame { luma_sum: 0x2_0000, max: 200, min: 3, ..Frame::default() };
        frame.histogram[1] = 0x0012_D687;
        shared.borrow_mut().publish(frame);
        assert!(!port.owns(at(0x60)), "sub-bank 0 has no histogram");
        port.write(BASE, 1, 0x55).unwrap();
        let byte = |p: &mut PictureStatsPort, r| p.read(at(r), 1).unwrap();
        assert_eq!([0x64, 0x65, 0x66, 0x67].map(|r| byte(&mut port, r)), [0x87, 0xD6, 0x12, 0]);
        assert_eq!(byte(&mut port, 0x36), 1, "half the luma sum");
        port.write(BASE, 1, 0x1A).unwrap();
        assert_eq!([byte(&mut port, 0x16), byte(&mut port, 0x17)], [200, 3]);
        port.write(BASE, 1, 0x22).unwrap();
        assert_eq!(byte(&mut port, 0x1C), 0x40, "frame count 1 in bits 7:6");
        assert_eq!(shared.borrow().histogram_reads, 4);
    }

    #[test]
    fn a_vsync_stays_pending_until_the_firmware_writes_it_back() {
        let shared = Shared::default();
        let mut port = PictureStatsPort(Rc::clone(&shared));
        shared.borrow_mut().vsync();
        assert_eq!(port.read(at(0x20), 1).unwrap(), u32::from(VSYNC_BIT));
        port.write(at(0x24), 1, u32::from(VSYNC_BIT)).unwrap();
        assert!(!shared.borrow().vsync_pending());
        assert_eq!(shared.borrow().acks, 1);
    }
}
