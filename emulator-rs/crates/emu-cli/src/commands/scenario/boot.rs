//! The boot a scenario run starts from: a snapshot at the first main-loop call, taken in learn mode (the boot itself
//! touches registers the table lacks once an EEPROM is attached) with the EEPROM that selects the input.

use crate::cli_scenario::RunOptions;
use crate::errors::usage;
use crate::exec::stop;
use crate::load;
use emu_devices::eeprom::I2cEeprom;

/// EEPROM byte holding the main input selection: value v selects window port v+1 (0 `DisplayPort` 1, 1 HDMI 1, 2 HDMI 2).
pub const SOURCE_AT: usize = 0x0C58;

/// A booted machine, as bytes.
pub struct Boot {
    /// Snapshot at the first main-loop call.
    pub snapshot: Vec<u8>,
    /// EEPROM contents at that point (what the firmware wrote during the boot).
    pub eeprom: Vec<u8>,
    /// The source byte the boot ran with, if one was set.
    pub source: Option<u8>,
}

/// Boots once with `eeprom` (and `source` written into a copy of it when given).
fn boot_once(opts: &RunOptions, eeprom: &[u8], source: Option<u8>) -> anyhow::Result<Boot> {
    let mut bytes = eeprom.to_vec();
    if let Some(v) = source {
        let slot = bytes.get_mut(SOURCE_AT).ok_or_else(|| usage("EEPROM image is too short for the source byte"))?;
        *slot = v;
    }
    let mut m = load::machine_with(&opts.image(), true, Some(&bytes))?;
    m.main_loop().and_then(|at| m.run_until(&[at], opts.limit)).map_err(|e| stop(&m, e))?;
    let eeprom = m.eeprom_data().unwrap_or(bytes);
    Ok(Boot { snapshot: m.snapshot(), eeprom, source })
}

/// The boot for a run. With `--eeprom FILE` or `--eeprom-blank` one boot; otherwise a blank boot makes the EEPROM the
/// firmware initialises, the source byte is set in it and a second boot follows (as the tests do).
pub fn boot(opts: &RunOptions, default_source: u8) -> anyhow::Result<Boot> {
    let source = opts.source;
    if let Some(path) = &opts.eeprom {
        return boot_once(opts, &load::read_file(path)?, source);
    }
    let blank = I2cEeprom::default().data().to_vec();
    if opts.eeprom_blank {
        return boot_once(opts, &blank, source);
    }
    let first = boot_once(opts, &blank, None)?;
    boot_once(opts, &first.eeprom, Some(source.unwrap_or(default_source)))
}
