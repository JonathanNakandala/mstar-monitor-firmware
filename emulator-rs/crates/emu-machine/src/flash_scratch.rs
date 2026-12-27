//! Scratch copies of a Dell UP2718Q flash image for boot tests, never written to a file or a device
//!. The one checksum recomputed here is the loader's plain CRC-32 over the scratch copy's
//! own prefix and stream. No signature or other check word is touched. The withheld spans are blanked on construction.

use crate::board::{Board, DELL_ID, embedded};
use crate::consts::{BOOT_LIMIT, STOCK_FLASH_LIMIT};
use crate::machine::Machine;
use emu_core::{EmuError, EmuResult};
use emu_devices::crc::crc32_boot;
use emu_devices::spi_nor::{PAGE, SpiNor};

/// Start of the unused part of the chip: all zero in the dump.
pub const HIGH_FLASH: u32 = 0x2D_0000;
const SECTOR: u32 = 0x1000;

/// What a boot from the reset address did.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum BootVerdict {
    /// The target address was reached.
    Reached,
    /// Stage 2 repeats its CRC over the same bytes and never leaves.
    CrcLoop(String),
    /// Any other stop, in the emulator's words.
    Failed(String),
}

/// A 16 MiB flash image in memory.
#[derive(Clone)]
pub struct ScratchFlash {
    bytes: Vec<u8>,
    withheld: Vec<(u32, u32)>,
    board: Board,
}

fn invalid(what: impl Into<String>) -> EmuError {
    EmuError::InvalidArgument(what.into())
}

fn span(at: u32, length: usize) -> std::ops::Range<usize> {
    at as usize..at as usize + length
}

impl ScratchFlash {
    /// A copy of `image` for the Dell board.
    ///
    /// # Errors
    /// An image that is not the size of the chip or has no readable partition table.
    pub fn new(image: &[u8]) -> EmuResult<Self> {
        let board = embedded(DELL_ID)?;
        if image.len() != board.flash.size as usize {
            return Err(invalid(format!("flash image of {} bytes", image.len())));
        }
        let withheld = board.withheld_ranges(image)?;
        let mut bytes = image.to_vec();
        for &(low, high) in &withheld {
            if let Some(s) = bytes.get_mut(low as usize..high as usize) {
                s.fill(0xFF);
            }
        }
        Ok(Self { bytes, withheld, board })
    }

    /// The bytes.
    #[must_use]
    pub fn image(&self) -> &[u8] {
        &self.bytes
    }

    fn writable(&self, at: u32, length: usize) -> EmuResult<()> {
        let end = u64::from(at) + length as u64;
        let touches = self.withheld.iter().any(|&(low, high)| u64::from(at) < u64::from(high) && end > u64::from(low));
        if touches || end > self.bytes.len() as u64 {
            return Err(invalid(format!("{at:#x}+{length:#x} is withheld or outside the chip")));
        }
        Ok(())
    }

    /// Replaces bytes of the copy.
    ///
    /// # Errors
    /// A range that is withheld or outside the chip.
    pub fn put(&mut self, at: u32, data: &[u8]) -> EmuResult<()> {
        self.writable(at, data.len())?;
        self.bytes.get_mut(span(at, data.len())).ok_or_else(|| invalid("outside"))?.copy_from_slice(data);
        Ok(())
    }

    /// Flips one bit (damage).
    ///
    /// # Errors
    /// As [`ScratchFlash::put`].
    pub fn flip(&mut self, at: u32) -> EmuResult<()> {
        let byte = *self.bytes.get(at as usize).ok_or_else(|| invalid("outside"))?;
        self.put(at, &[byte ^ 1])
    }

    /// Puts a module into unused flash the stock driver can read, erasing its sectors first.
    ///
    /// # Errors
    /// An address that is not a sector start in `[HIGH_FLASH, 8 MiB)`, or sectors that are not blank (all 0 or all FF).
    pub fn place_high(&mut self, at: u32, module: &[u8]) -> EmuResult<()> {
        let room = (module.len() as u32).next_multiple_of(SECTOR);
        if !at.is_multiple_of(SECTOR)
            || at < HIGH_FLASH
            || u64::from(at) + u64::from(room) > u64::from(STOCK_FLASH_LIMIT)
        {
            return Err(invalid(format!("{at:#x}: not a sector in unused flash below the stock driver's 8 MiB")));
        }
        let old = self.bytes.get(span(at, room as usize)).ok_or_else(|| invalid("outside"))?;
        if !(old.iter().all(|&b| b == 0) || old.iter().all(|&b| b == 0xFF)) {
            return Err(invalid(format!("{at:#x}: not blank")));
        }
        let mut sectors = vec![0xFF; room as usize];
        sectors.get_mut(..module.len()).ok_or_else(|| invalid("module"))?.copy_from_slice(module);
        self.put(at, &sectors)
    }

    fn crc_fields(&self) -> EmuResult<(std::ops::Range<usize>, u32)> {
        let at = self.board.identify.descriptor_offset;
        let word = |o: u32| {
            let b = self.bytes.get(span(at + o, 4)).and_then(|b| <[u8; 4]>::try_from(b).ok());
            b.map(u32::from_le_bytes).ok_or_else(|| invalid("no descriptor"))
        };
        let (start, end) = (word(0)?, word(0x0C)?);
        self.writable(start, end.saturating_sub(start) as usize)?;
        Ok((start as usize..end as usize, at + 0x14))
    }

    /// Stores the plain CRC-32 of this copy's prefix and stream in the descriptor word the loader compares.
    ///
    /// # Errors
    /// A descriptor that names no usable range.
    pub fn stamp_boot_crc(&mut self) -> EmuResult<()> {
        let (range, word) = self.crc_fields()?;
        let crc = crc32_boot(self.bytes.get(range).ok_or_else(|| invalid("range"))?);
        self.put(word, &crc.to_le_bytes())
    }

    /// The sectors in which `self` and `other` differ, ascending.
    #[must_use]
    pub fn changed_sectors(&self, other: &Self) -> Vec<u32> {
        let pairs = self.bytes.chunks(SECTOR as usize).zip(other.bytes.chunks(SECTOR as usize));
        pairs.enumerate().filter(|(_, (a, b))| a != b).map(|(i, _)| i as u32 * SECTOR).collect()
    }

    /// Writes `target`'s content of `sectors`, in that order, through the chip model (erase 4 KB, then its 16 pages) and
    /// cuts the power after `cells` erased or programmed bytes: `8192 * sectors.len()` completes the write.
    ///
    /// # Errors
    /// A withheld sector, or one outside the chip.
    pub fn interrupted_write(&self, target: &Self, sectors: &[u32], cells: u64) -> EmuResult<Self> {
        let mut chip = SpiNor::new(&self.bytes, self.withheld.clone());
        chip.cut_power_after(cells);
        for &at in sectors {
            self.writable(at, SECTOR as usize)?;
            let head = |op: u8, a: u32| [op, (a >> 16) as u8, (a >> 8) as u8, a as u8];
            chip.transaction(&[0x06], 0);
            chip.transaction(&head(0x20, at), 0);
            for page in (at..at + SECTOR).step_by(PAGE as usize) {
                let mut command = head(0x02, page).to_vec();
                command.extend_from_slice(target.bytes.get(span(page, PAGE as usize)).unwrap_or_default());
                chip.transaction(&[0x06], 0);
                chip.transaction(&command, 0);
            }
        }
        let mut out = self.clone();
        for &at in sectors {
            let now = chip.bytes(at, SECTOR).ok_or_else(|| invalid("unreadable sector"))?;
            out.put(at, now)?;
        }
        Ok(out)
    }

    /// A machine on this image, run from the reset address to `target`.
    ///
    /// # Errors
    /// A machine that cannot be built; a boot that stops short is a verdict, not an error.
    pub fn boot(&self, target: u32) -> EmuResult<(BootVerdict, Machine)> {
        self.boot_within(target, BOOT_LIMIT)
    }

    /// [`ScratchFlash::boot`] giving up after `limit` instructions.
    ///
    /// # Errors
    /// As [`ScratchFlash::boot`].
    pub fn boot_within(&self, target: u32, limit: u64) -> EmuResult<(BootVerdict, Machine)> {
        let mut machine = Machine::from_board(&self.bytes, self.board.clone())?;
        let verdict = match machine.run_until(&[target], limit) {
            Ok(_) => BootVerdict::Reached,
            Err(EmuError::CrcLoop(s)) => BootVerdict::CrcLoop(s),
            Err(e) => BootVerdict::Failed(e.to_string()),
        };
        Ok((verdict, machine))
    }
}
