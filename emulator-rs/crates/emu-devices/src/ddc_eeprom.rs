//! A 24C02-class serial EEPROM as the Dell's external HDMI EDID parts are modelled: 256 bytes, one-byte
//! word address, 8-byte write pages, 7-bit bus address 0x50 (the firmware's control byte 0xA0 / 0xA1).
//!
//! Evidence: the page size and the one-byte offset are what the application's page writer does (`0x27c818`, label):
//! it splits every write at 8-byte boundaries and sends one offset byte [C]; the control byte 0xA0 [C]; that the part
//! is a 24C02 is inferred from those [I]. Not known [U]: the real part number, its write-protect wiring and its write
//! cycle time. Modelled as assumptions [A]: data bytes of a write are held in the page buffer and land at the stop; a
//! write cycle then refuses `cycle_polls` address bytes (default 2; the firmware retries an unanswered address up to
//! ten times, `0x27ffb4`, so any value up to 9 passes), a page address wraps inside its page, a read wraps at 256.

use crate::i2c_slaves::I2cSlave;

/// Bytes in the part.
pub const SIZE: usize = 256;
/// Write page, bytes [C: the firmware's page writer].
pub const PAGE: usize = 8;
/// The 7-bit bus address (control byte 0xA0 for writes, 0xA1 for reads) [C].
pub const ADDRESS: u8 = 0x50;

/// The EEPROM as an [`I2cSlave`].
#[derive(Clone, Debug)]
pub struct Eeprom24c02 {
    mem: [u8; SIZE],
    ptr: u8,
    /// True once the word address of the current write was received.
    have_offset: bool,
    pending: Vec<(u8, u8)>,
    busy: u8,
    cycle_polls: u8,
    /// `(offset, bytes)` per committed write, in order (the bytes as sent, before page wrap).
    pub writes: Vec<(u8, Vec<u8>)>,
    /// Address bytes refused because a write cycle was running.
    pub refused: u32,
    /// Bytes handed out by reads.
    pub reads: u64,
    sent: Vec<u8>,
    first: u8,
}

impl Default for Eeprom24c02 {
    fn default() -> Self {
        Self::new()
    }
}

impl Eeprom24c02 {
    /// An erased part (all 0xFF).
    #[must_use]
    pub fn new() -> Self {
        Self::with_image([0xFF; SIZE])
    }

    /// A part holding `image`.
    #[must_use]
    pub fn with_image(image: [u8; SIZE]) -> Self {
        Self {
            mem: image,
            ptr: 0,
            have_offset: false,
            pending: Vec::new(),
            busy: 0,
            cycle_polls: 2,
            writes: Vec::new(),
            refused: 0,
            reads: 0,
            sent: Vec::new(),
            first: 0,
        }
    }

    /// How many address bytes a write cycle refuses [A].
    pub fn set_cycle_polls(&mut self, polls: u8) {
        self.cycle_polls = polls;
    }

    /// The memory.
    #[must_use]
    pub fn data(&self) -> &[u8; SIZE] {
        &self.mem
    }

    /// True while a write cycle is running.
    #[must_use]
    pub fn is_busy(&self) -> bool {
        self.busy > 0
    }

    /// Erases the part and the logs (a fresh chip).
    pub fn erase(&mut self) {
        *self = Self { cycle_polls: self.cycle_polls, ..Self::new() };
    }
}

impl I2cSlave for Eeprom24c02 {
    fn address(&self) -> u8 {
        ADDRESS
    }

    fn ready(&mut self) -> bool {
        if self.busy == 0 {
            return true;
        }
        self.busy -= 1;
        self.refused += 1;
        false
    }

    fn start(&mut self, read: bool) {
        if !read {
            self.have_offset = false;
            self.pending.clear();
            self.sent.clear();
        }
    }

    fn write(&mut self, byte: u8) -> bool {
        if !self.have_offset {
            (self.ptr, self.first, self.have_offset) = (byte, byte, true);
            return true;
        }
        self.pending.push((self.ptr, byte));
        self.sent.push(byte);
        let page = self.ptr & !(PAGE as u8 - 1);
        self.ptr = page | (self.ptr.wrapping_add(1) & (PAGE as u8 - 1));
        true
    }

    fn read(&mut self) -> u8 {
        let b = self.mem.get(usize::from(self.ptr)).copied().unwrap_or(0xFF);
        self.ptr = self.ptr.wrapping_add(1);
        self.reads += 1;
        b
    }

    fn stop(&mut self) {
        if self.pending.is_empty() {
            return;
        }
        for (at, byte) in self.pending.drain(..) {
            if let Some(cell) = self.mem.get_mut(usize::from(at)) {
                *cell = byte;
            }
        }
        self.writes.push((self.first, std::mem::take(&mut self.sent)));
        self.busy = self.cycle_polls;
    }

    fn save(&self) -> Vec<u8> {
        let mut v = self.mem.to_vec();
        v.extend([self.ptr, u8::from(self.have_offset), self.busy]);
        v
    }

    fn load(&mut self, data: &[u8]) -> bool {
        let Some((mem, [ptr, have, busy])) =
            data.split_at_checked(SIZE).and_then(|(m, t)| Some((m, <[u8; 3]>::try_from(t).ok()?)))
        else {
            return false;
        };
        self.mem.copy_from_slice(mem);
        (self.ptr, self.have_offset, self.busy) = (ptr, have != 0, busy);
        self.pending.clear();
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::i2c_bus::I2cBus;

    fn bus() -> I2cBus {
        let mut b = I2cBus::new();
        b.attach(Box::new(Eeprom24c02::new()));
        b
    }

    fn write(b: &mut I2cBus, offset: u8, data: &[u8]) -> bool {
        b.start();
        if !b.write(0xA0).unwrap_or(false) {
            b.stop();
            return false;
        }
        let _ = b.write(offset);
        for d in data {
            let _ = b.write(*d);
        }
        b.stop();
        true
    }

    fn read(b: &mut I2cBus, offset: u8, n: usize) -> Vec<u8> {
        b.start();
        let _ = b.write(0xA0);
        let _ = b.write(offset);
        b.start();
        let _ = b.write(0xA1);
        let out = (0..n).map(|_| b.read().unwrap_or(0)).collect();
        b.stop();
        out
    }

    #[test]
    fn a_page_lands_at_the_stop_and_reads_back_with_a_repeated_start() {
        let mut b = bus();
        assert!(write(&mut b, 0x10, &[1, 2, 3, 4, 5, 6, 7, 8]));
        // the write cycle refuses the next two address bytes, then the part answers
        assert!(!write(&mut b, 0, &[]));
        assert!(!write(&mut b, 0, &[]));
        assert_eq!(read(&mut b, 0x0E, 12), [0xFF, 0xFF, 1, 2, 3, 4, 5, 6, 7, 8, 0xFF, 0xFF]);
    }

    #[test]
    fn a_write_past_the_page_end_wraps_inside_the_page() {
        let mut e = Eeprom24c02::new();
        e.set_cycle_polls(0);
        e.start(false);
        e.write(0x05);
        for b in [10, 11, 12, 13, 14] {
            e.write(b);
        }
        e.stop();
        assert_eq!(&e.data()[..8], &[13, 14, 0xFF, 0xFF, 0xFF, 10, 11, 12], "bytes 3..5 wrap onto offsets 0 and 1");
        assert_eq!(e.writes, [(5, vec![10, 11, 12, 13, 14])]);
    }

    #[test]
    fn nothing_changes_without_a_stop_and_snapshots_round_trip() {
        let mut e = Eeprom24c02::new();
        e.start(false);
        e.write(0);
        e.write(0x55);
        assert_eq!(e.data()[0], 0xFF);
        e.stop();
        let saved = e.save();
        let mut f = Eeprom24c02::new();
        assert!(f.load(&saved) && f.data()[0] == 0x55 && f.is_busy());
        assert!(!f.load(&saved[1..]));
    }
}
