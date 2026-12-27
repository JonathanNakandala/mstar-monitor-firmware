//! Snapshot and restore of the EEPROM state (contents, write log, counters, protocol state).

use super::{I2cEeprom, Mode, Phase};
use crate::codec::{Reader, Writer};
use emu_core::{EmuError, EmuResult};

impl I2cEeprom {
    /// State as bytes (contents, write log, counters, protocol state).
    #[must_use]
    pub fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.bytes(&self.data).u64(self.reads).u32(self.address_errors);
        let phase = [Phase::Idle, Phase::Rx, Phase::Ack, Phase::Tx, Phase::MasterAck];
        let mode = [Mode::Control, Mode::AddressHigh, Mode::AddressLow, Mode::Writing];
        w.u8(phase.iter().position(|p| *p == self.phase).unwrap_or(0) as u8);
        w.u8(self.mode.map_or(0xFF, |m| mode.iter().position(|x| *x == m).unwrap_or(0) as u8));
        w.u8(self.count).u8(self.shift).u8(self.drive).bool(self.sending).u8(self.out).bool(self.master_ack);
        w.bytes(&self.pending).u32(self.first).u8(self.scl).u8(self.sda).u32(self.pointer).u32(self.block);
        w.u32(self.writes.len() as u32);
        for (offset, bytes) in &self.writes {
            w.u32(*offset).bytes(bytes);
        }
        w.finish()
    }

    /// Restores [`I2cEeprom::snapshot`] output.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] for a truncated, oversized or inconsistent snapshot.
    pub fn restore(&mut self, snapshot: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(snapshot);
        let mut next = Self::with_image(r.bytes()?)?;
        (next.reads, next.address_errors) = (r.u64()?, r.u32()?);
        next.phase = match r.u8()? {
            0 => Phase::Idle,
            1 => Phase::Rx,
            2 => Phase::Ack,
            3 => Phase::Tx,
            4 => Phase::MasterAck,
            p => return Err(EmuError::InvalidImage(format!("eeprom phase {p}"))),
        };
        next.mode = match r.u8()? {
            0 => Some(Mode::Control),
            1 => Some(Mode::AddressHigh),
            2 => Some(Mode::AddressLow),
            3 => Some(Mode::Writing),
            0xFF => None,
            m => return Err(EmuError::InvalidImage(format!("eeprom mode {m}"))),
        };
        (next.count, next.shift, next.drive, next.sending) = (r.u8()?, r.u8()?, r.u8()?, r.bool()?);
        (next.out, next.master_ack, next.pending) = (r.u8()?, r.bool()?, r.bytes()?.to_vec());
        (next.first, next.scl, next.sda, next.pointer, next.block) = (r.u32()?, r.u8()?, r.u8()?, r.u32()?, r.u32()?);
        for _ in 0..r.u32()? {
            next.writes.push((r.u32()?, r.bytes()?.to_vec()));
        }
        r.done()?;
        *self = next;
        Ok(())
    }
}
