//! The `load` fields that make a second boot of the same monitor: `keep_eeprom` carries the emulated EEPROM of the
//! machine that was loaded into the new one, and `wake_cause` presets what the standby CPU hands to the application at a
//! start. `eeprom` (a file) starts the machine on generated test content instead. The EEPROM fields are for the boards whose
//! settings were seen to survive a restart here ([`KEEPS`]); `wake_cause` is Dell UP2718Q only.
//!
//! The hand-off [I]: the standby CPU writes the cause to RIU 0x103380 and the application copies it to RAM 0x46a46c when
//! RIU 0x10181E reads 2; here the two registers are fixed reads of the board.

use crate::proto::{Args, Failure};
use emu_devices::eeprom::I2cEeprom;
use emu_machine::{Board, Machine};

/// Boards that keep their settings in the modelled EEPROM.
const KEEPS: [&str; 3] = ["dell-up2718q", "dell-up2718q-update", "dough-spectrum-one"];
const CAUSE: u32 = 0xa020_6700;
const HANDOVER_FLAG: u32 = 0xa020_303c;

/// What a load carries over from before it.
pub(crate) struct PowerCycle {
    eeprom: Option<Vec<u8>>,
    wake_cause: Option<u8>,
}

impl PowerCycle {
    /// Reads the fields; `carried` is the EEPROM of the machine loaded before, if it had one.
    pub(crate) fn parse(a: &Args, carried: Option<Vec<u8>>) -> Result<Self, Failure> {
        let file = a.opt_str("eeprom")?;
        let eeprom = if a.opt_bool("keep_eeprom")?.unwrap_or(false) {
            if file.is_some() || a.opt_value("settings").is_some() {
                return Err(Failure::bad("eeprom, keep_eeprom and settings exclude each other"));
            }
            let none =
                || Failure::bad("keep_eeprom: no loaded machine with an EEPROM (load with effects devices first)");
            Some(carried.ok_or_else(none)?)
        } else if let Some(path) = file {
            if a.opt_value("settings").is_some() {
                return Err(Failure::bad("eeprom, keep_eeprom and settings exclude each other"));
            }
            let data = emu_core::dump::read(path).map_err(|e| Failure::new("io", format!("{path}: {e}")))?;
            I2cEeprom::with_image(&data).map_err(|e| Failure::bad(e.to_string()))?;
            Some(data)
        } else {
            None
        };
        let wake_cause = match a.opt_u32("wake_cause")? {
            None => None,
            Some(c) => Some(u8::try_from(c).map_err(|_| Failure::bad("wake_cause: one byte"))?),
        };
        Ok(Self { eeprom, wake_cause })
    }

    /// Whether this boot differs from a boot from the cache.
    pub(crate) fn active(&self) -> bool {
        self.eeprom.is_some() || self.wake_cause.is_some()
    }

    /// Adds the wake cause registers to the board.
    pub(crate) fn board(&self, mut board: Board) -> Result<Board, Failure> {
        if !self.active() {
            return Ok(board);
        }
        if self.eeprom.is_some() && !KEEPS.contains(&board.id.as_str()) {
            return Err(Failure::bad(format!("eeprom and keep_eeprom are known for {} only", KEEPS.join(", "))));
        }
        if self.wake_cause.is_some() && !board.id.starts_with("dell-up2718q") {
            return Err(Failure::bad("wake_cause is known for dell-up2718q only"));
        }
        if let Some(c) = self.wake_cause {
            // Four bytes, two per 16-bit register.
            board.fixed_reads.extend([(CAUSE, u32::from(c)), (CAUSE + 1, 0), (CAUSE + 4, 0), (CAUSE + 5, 0)]);
            board.fixed_reads.push((HANDOVER_FLAG, 2));
        }
        Ok(board)
    }

    /// Attaches the carried EEPROM, before the first instruction.
    pub(crate) fn attach(&self, m: &mut Machine) -> Result<(), Failure> {
        if let Some(data) = &self.eeprom {
            let part = I2cEeprom::with_image(data).map_err(|e| Failure::new("emulator", e.to_string()))?;
            m.attach_eeprom(part);
        }
        Ok(())
    }
}
