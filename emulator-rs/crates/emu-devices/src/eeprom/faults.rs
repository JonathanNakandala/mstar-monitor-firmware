//! What the fitted part may do that the bare model does not: answer only its own two addresses, stay busy after a
//! write, and go wrong once (a byte changed or refused on the wire, power lost during a write cycle). All off unless
//! [`I2cEeprom::set_part`] is called, and none of it is in snapshots: a restore gives the bare model again.
//! The part on the monitor is not identified, so every behaviour here is an assumption about it [U].

use super::I2cEeprom;

/// What a power cut during a write cycle leaves in the cells being programmed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Torn {
    /// Nothing was programmed.
    Old,
    /// Everything was programmed.
    New,
    /// Erased, not yet programmed.
    Erased,
    /// Each cell on its own: old, new, erased or a random value (seeded).
    Mixed(u32),
}

/// One fault. Byte numbers count from [`I2cEeprom::set_part`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Fault {
    /// The `byte`th byte the chip receives (control, address or data) arrives with `mask` flipped.
    Flip {
        /// Index of the received byte.
        byte: u64,
        /// Bits to flip.
        mask: u8,
    },
    /// The chip does not acknowledge the `byte`th byte it receives and ignores the rest of the transaction.
    Nak {
        /// Index of the received byte.
        byte: u64,
    },
    /// The `byte`th byte the chip sends reaches the master with `mask` flipped.
    FlipSent {
        /// Index of the sent byte.
        byte: u64,
        /// Bits to flip.
        mask: u8,
    },
    /// Power is lost in the `cycle`th write cycle. The chip is dead from then on.
    Cut {
        /// Index of the write cycle.
        cycle: u64,
        /// What the cells hold afterwards.
        torn: Torn,
        /// 0: only the cells written are at risk; else every cell of the aligned page of this size.
        page: u32,
    },
}

/// The part's behaviour and at most one fault (single-fault analysis).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Part {
    /// Acknowledge only 0xA0-0xA3 (A2 and A1 tied low); the bare model takes 0xA0-0xAF.
    pub own_address_only: bool,
    /// Control bytes refused after each write cycle while the part programs its cells.
    pub busy_naks: u32,
    /// The fault, if any.
    pub fault: Option<Fault>,
}

/// Traffic since [`I2cEeprom::set_part`].
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Traffic {
    /// Bytes from the master.
    pub received: u64,
    /// Bytes to the master.
    pub sent: u64,
    /// Write cycles (a stop or start after data bytes).
    pub cycles: u64,
}

#[derive(Clone, Debug, Default)]
pub(super) struct Chip {
    part: Part,
    traffic: Traffic,
    busy: u32,
    dead: bool,
    /// Cells of the open write as they were before it.
    before: Vec<(usize, u8)>,
}

impl Chip {
    /// A byte from the master as the chip sees it; `None`: not acknowledged.
    pub(super) fn receive(&mut self, value: u8, control: bool) -> Option<u8> {
        let n = self.traffic.received;
        self.traffic.received += 1;
        let value = match self.part.fault {
            Some(Fault::Nak { byte }) if byte == n => return None,
            Some(Fault::Flip { byte, mask }) if byte == n => value ^ mask,
            _ => value,
        };
        if self.dead || control && self.part.own_address_only && value & 0xFC != 0xA0 {
            return None;
        }
        if control && self.busy > 0 {
            self.busy -= 1;
            return None;
        }
        Some(value)
    }

    pub(super) fn send(&mut self, value: u8) -> u8 {
        let n = self.traffic.sent;
        self.traffic.sent += 1;
        match self.part.fault {
            _ if self.dead => 0xFF,
            Some(Fault::FlipSent { byte, mask }) if byte == n => value ^ mask,
            _ => value,
        }
    }

    pub(super) fn keep(&mut self, at: usize, old: u8) {
        self.before.push((at, old));
    }

    /// Ends a write: the write cycle, and the power cut if it is this one.
    pub(super) fn commit(&mut self, data: &mut [u8]) {
        let before = std::mem::take(&mut self.before);
        let Some(&(first, _)) = before.first() else { return };
        let n = self.traffic.cycles;
        self.traffic.cycles += 1;
        self.busy = self.part.busy_naks;
        let Some(Fault::Cut { cycle, torn, page }) = self.part.fault else { return };
        if cycle != n {
            return;
        }
        self.dead = true;
        let mut cells: Vec<usize> = if page == 0 {
            before.iter().map(|&(at, _)| at).collect()
        } else {
            let size = page as usize;
            (first - first % size..first - first % size + size).collect()
        };
        cells.sort_unstable();
        cells.dedup();
        for at in cells {
            let Some(cell) = data.get_mut(at) else { continue };
            let new = *cell;
            let old = before.iter().find(|b| b.0 == at).map_or(new, |b| b.1);
            *cell = match torn {
                Torn::Old => old,
                Torn::New => new,
                Torn::Erased => 0xFF,
                Torn::Mixed(seed) => mixed(seed, at, old, new),
            };
        }
    }
}

fn mixed(seed: u32, at: usize, old: u8, new: u8) -> u8 {
    let mut x = u64::from(seed) << 32 | at as u64;
    x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    x ^= x >> 31;
    match x & 3 {
        0 => old,
        1 => new,
        2 => 0xFF,
        _ => (x >> 8) as u8,
    }
}

impl I2cEeprom {
    /// Gives the chip the behaviour of `part` and restarts the traffic counts. A chip that lost power is back.
    pub fn set_part(&mut self, part: Part) {
        self.chip = Chip { part, ..Chip::default() };
    }

    /// Traffic since the last [`I2cEeprom::set_part`].
    #[must_use]
    pub fn traffic(&self) -> Traffic {
        self.chip.traffic
    }

    /// The power cut has happened.
    #[must_use]
    pub fn lost_power(&self) -> bool {
        self.chip.dead
    }
}
