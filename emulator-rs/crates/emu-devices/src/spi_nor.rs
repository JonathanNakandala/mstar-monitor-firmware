//! A serial NOR flash chip (MX25L12835F, the Dell UP2718Q's) as its command set sees it: write enable, page program,
//! sector/block/chip erase, status register with block protect and the hardware protect mode. Opt-in; it works on its
//! own in-memory copy and logs every erase and write (operation, address, length, outcome; never data bytes).
//! Datasheet v1.7 Table 2 with TB=0 (top protect) and QE=0 [C]; operations complete at once (WIP always reads 0) [I].
//! Spans given as opaque (Secure R2) are blanked in the copy, never read back, and refuse erase and program.

mod power;

/// Page program size.
pub const PAGE: u32 = 256;
const BLOCK_64K: u32 = 0x1_0000;
const SRWD: u8 = 0x80;
const WEL: u8 = 0x02;
/// JEDEC id of the chip [C: read from the real one].
pub const JEDEC_ID: [u8; 3] = [0xC2, 0x20, 0x18];
/// Configuration register as delivered and as read live [C].
pub const CONFIGURATION: u8 = 0x07;

/// What was asked of the chip that could change it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FlashOp {
    /// `02`.
    PageProgram,
    /// `20`.
    SectorErase4K,
    /// `52`.
    BlockErase32K,
    /// `D8`.
    BlockErase64K,
    /// `60` or `C7`.
    ChipErase,
    /// `01`: `length` is 0 and `address` is the value written.
    WriteStatus,
}

/// What the chip did.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    /// Carried out.
    Applied,
    /// Ignored: no write enable before it.
    NoWriteEnable,
    /// Ignored: block protected, or status register locked by SRWD with WP# low.
    Protected,
    /// Refused by the model: the range touches an opaque span.
    Opaque,
    /// Cut short, or not done at all, because the power went ([`SpiNor::cut_power_after`]).
    PowerLost,
}

/// One log line. No data bytes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct FlashEvent {
    /// Operation.
    pub op: FlashOp,
    /// First byte affected (for [`FlashOp::WriteStatus`], the value).
    pub address: u32,
    /// Bytes affected.
    pub length: u32,
    /// Result.
    pub outcome: Outcome,
}

/// The chip.
#[derive(Clone, Debug)]
pub struct SpiNor {
    array: Vec<u8>,
    opaque: Vec<(u32, u32)>,
    status: u8,
    wel: bool,
    power: power::Power,
    /// Level of the WP# pin.
    pub wp_high: bool,
    /// Every erase, program and status write, in order.
    pub log: Vec<FlashEvent>,
}

impl SpiNor {
    /// A chip holding a copy of `image`, unprotected. `opaque` are `[start, end)` spans that are blanked in the copy.
    #[must_use]
    pub fn new(image: &[u8], opaque: Vec<(u32, u32)>) -> Self {
        let mut array = image.to_vec();
        for &(low, high) in &opaque {
            if let Some(span) = array.get_mut(low as usize..(high as usize).min(image.len())) {
                span.fill(0xFF);
            }
        }
        let power = power::Power::default();
        Self { array, opaque, status: 0, wel: false, power, wp_high: true, log: Vec::new() }
    }

    /// The power goes after `cells` more bytes have been erased or programmed; that operation is left partial.
    pub fn cut_power_after(&mut self, cells: u64) {
        self.power.cut_after(cells);
    }

    /// Whether a cut has happened.
    #[must_use]
    pub fn power_lost(&self) -> bool {
        self.power.lost()
    }

    /// The status register as `05` returns it.
    #[must_use]
    pub fn status(&self) -> u8 {
        self.status | if self.wel { WEL } else { 0 }
    }

    /// The copy's bytes of `[address, address + length)`; `None` outside the chip or touching an opaque span.
    #[must_use]
    pub fn bytes(&self, address: u32, length: u32) -> Option<&[u8]> {
        if self.is_opaque(address, length) {
            return None;
        }
        self.array.get(address as usize..address as usize + length as usize)
    }

    fn is_opaque(&self, address: u32, length: u32) -> bool {
        self.opaque.iter().any(|&(low, high)| address < high && address.saturating_add(length) > low)
    }

    /// First protected byte; the chip's length when nothing is protected (`BP` levels 9 to 15 protect everything).
    #[must_use]
    pub fn protected_from(&self) -> u32 {
        let size = self.array.len() as u32;
        match u32::from(self.status >> 2 & 0x0F) {
            0 => size,
            level @ 1..=8 => size.saturating_sub((1 << (level - 1)) * BLOCK_64K),
            _ => 0,
        }
    }

    /// One chip-select period: `command` is the bytes sent (opcode, address, data), `read` the bytes clocked back.
    pub fn transaction(&mut self, command: &[u8], read: usize) -> Vec<u8> {
        let Some((&opcode, rest)) = command.split_first() else { return vec![0xFF; read] };
        let address = rest.iter().take(3).fold(0u32, |a, &b| a << 8 | u32::from(b));
        match opcode {
            0x06 => self.wel = true,
            0x04 => self.wel = false,
            0x05 => return vec![self.status(); read],
            0x15 => return vec![CONFIGURATION; read],
            0x9F => return JEDEC_ID.iter().copied().cycle().take(read).collect(),
            0x01 => self.write_status(rest.first().copied()),
            0x02 => self.program(address, rest.get(3..).unwrap_or_default()),
            0x20 => self.erase(FlashOp::SectorErase4K, address, 0x1000),
            0x52 => self.erase(FlashOp::BlockErase32K, address, 0x8000),
            0xD8 => self.erase(FlashOp::BlockErase64K, address, BLOCK_64K),
            0x60 | 0xC7 => self.erase(FlashOp::ChipErase, 0, self.array.len() as u32),
            0x03 => {
                let data = self.bytes(address, read as u32).map(<[u8]>::to_vec);
                return data.unwrap_or_else(|| vec![0xFF; read]);
            }
            _ => {}
        }
        vec![0xFF; read]
    }

    fn write_status(&mut self, value: Option<u8>) {
        let Some(value) = value else { return };
        let outcome = if self.power.lost() {
            Outcome::PowerLost
        } else if !self.wel {
            Outcome::NoWriteEnable
        } else if self.status & SRWD != 0 && !self.wp_high {
            Outcome::Protected
        } else {
            self.status = value & !(WEL | 1);
            Outcome::Applied
        };
        self.wel = false;
        self.log.push(FlashEvent { op: FlashOp::WriteStatus, address: u32::from(value), length: 0, outcome });
    }

    fn judge(&self, address: u32, length: u32) -> Outcome {
        if self.power.lost() {
            Outcome::PowerLost
        } else if !self.wel {
            Outcome::NoWriteEnable
        } else if address.saturating_add(length) > self.protected_from() {
            Outcome::Protected
        } else if self.is_opaque(address, length) {
            Outcome::Opaque
        } else {
            Outcome::Applied
        }
    }

    fn erase(&mut self, op: FlashOp, address: u32, length: u32) {
        let start = address & !(length.saturating_sub(1));
        let mut outcome = self.judge(start, length);
        if outcome == Outcome::Applied {
            let done = self.power.grant(length);
            if let Some(span) = self.array.get_mut(start as usize..start as usize + done as usize) {
                span.fill(0xFF);
            }
            if done < length {
                outcome = Outcome::PowerLost;
            }
        }
        self.wel = false;
        self.log.push(FlashEvent { op, address: start, length, outcome });
    }

    /// Programming only clears bits, and wraps inside the 256-byte page.
    fn program(&mut self, address: u32, data: &[u8]) {
        let page = address & !(PAGE - 1);
        let length = (data.len() as u32).min(PAGE);
        let mut outcome = self.judge(page, PAGE);
        if outcome == Outcome::Applied {
            let skipped = data.len() - length as usize;
            let done = self.power.grant(length);
            if done < length {
                outcome = Outcome::PowerLost;
            }
            for (i, &byte) in data.iter().enumerate().skip(skipped).take(done as usize) {
                let at = page + (address.wrapping_add(i as u32) & (PAGE - 1));
                if let Some(cell) = self.array.get_mut(at as usize) {
                    *cell &= byte;
                }
            }
        }
        self.wel = false;
        self.log.push(FlashEvent { op: FlashOp::PageProgram, address, length, outcome });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SIZE: u32 = 0x100_0000;

    fn chip() -> SpiNor {
        SpiNor::new(&vec![0x0F; SIZE as usize], vec![(0x20_0000, 0x20_1000)])
    }

    fn outcomes(c: &SpiNor) -> Vec<Outcome> {
        c.log.iter().map(|e| e.outcome).collect()
    }

    #[test]
    fn erase_and_program_need_write_enable_and_program_only_clears_bits() {
        let mut c = chip();
        c.transaction(&[0x20, 0x01, 0x00, 0x10], 0);
        assert_eq!(c.bytes(0x1_0010, 1), Some(&[0x0F][..]));
        c.transaction(&[0x06], 0);
        c.transaction(&[0x20, 0x01, 0x00, 0x10], 0);
        assert_eq!(c.bytes(0x1_0000, 2), Some(&[0xFF, 0xFF][..]));
        c.transaction(&[0x06], 0);
        c.transaction(&[0x02, 0x01, 0x00, 0xFF, 0xA5, 0x3C], 0);
        assert_eq!((c.bytes(0x1_00FF, 1), c.bytes(0x1_0000, 1)), (Some(&[0xA5][..]), Some(&[0x3C][..])));
        assert_eq!(outcomes(&c), [Outcome::NoWriteEnable, Outcome::Applied, Outcome::Applied]);
        assert_eq!(c.status(), 0, "the latch drops after the operation");
    }

    #[test]
    fn status_8c_protects_the_top_four_blocks_and_locks_the_register_when_wp_is_low() {
        let mut c = chip();
        c.transaction(&[0x06], 0);
        c.transaction(&[0x01, 0x8C], 0);
        assert_eq!((c.status(), c.protected_from()), (0x8C, 0xFC_0000));
        for (address, want) in [(0xFB_F000u32, Outcome::Applied), (0xFC_0000, Outcome::Protected)] {
            c.transaction(&[0x06], 0);
            let [_, a, b, d] = address.to_be_bytes();
            c.transaction(&[0x20, a, b, d], 0);
            assert_eq!(c.log.last().map(|e| e.outcome), Some(want));
        }
        c.wp_high = false;
        c.transaction(&[0x06], 0);
        c.transaction(&[0x01, 0x00], 0);
        assert_eq!((c.log.last().map(|e| e.outcome), c.status()), (Some(Outcome::Protected), 0x8C));
    }

    #[test]
    fn an_opaque_span_is_blank_unreadable_and_refuses_changes() {
        let mut c = chip();
        assert_eq!(c.bytes(0x20_0000, 1), None);
        assert_eq!(c.transaction(&[0x03, 0x20, 0x00, 0x00], 2), [0xFF, 0xFF]);
        for command in [&[0x20, 0x20, 0x00, 0x00][..], &[0xD8, 0x20, 0x00, 0x00], &[0xC7]] {
            c.transaction(&[0x06], 0);
            c.transaction(command, 0);
        }
        assert_eq!(outcomes(&c), [Outcome::Opaque; 3]);
    }
}
