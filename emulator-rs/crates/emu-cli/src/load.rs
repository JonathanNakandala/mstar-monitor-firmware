//! Reading the flash image and building the machine.

use crate::cli::Image;
use crate::errors::usage;
use anyhow::Context;
use emu_bus::StrictTable;
use emu_devices::eeprom::I2cEeprom;
use emu_machine::{Machine, Settings, attach_settings};
use std::path::Path;

/// Reads a file, naming it in the error (exit 2).
pub fn read_file(path: &Path) -> anyhow::Result<Vec<u8>> {
    emu_core::dump::read(path).map_err(|e| usage(format!("cannot read {}: {e}", path.display())))
}

/// The image bytes (patched if `--patch`) and the resolved board profile (prints the decision on stderr).
pub fn flash_and_board(image: &Image) -> anyhow::Result<(Vec<u8>, emu_machine::Board)> {
    let mut flash = read_file(&image.flash)?;
    if let Some(path) = &image.patch {
        apply_patch(&mut flash, path)?;
    }
    let board = crate::delivery_flag::apply(crate::pm_flags::apply(crate::board::resolve(image, &flash)?));
    note_unlisted_build(&board, &flash)?;
    Ok((flash, board))
}

/// Says so when the profile's addresses are per version and the file's program is none of them: without the timer's
/// handler the program waits for ever, and `stuck` alone would not say why.
fn note_unlisted_build(board: &emu_machine::Board, flash: &[u8]) -> anyhow::Result<()> {
    if board.builds.is_empty() || board.interrupt.handler.is_some() || board.build_of(flash)?.is_some() {
        return Ok(());
    }
    eprintln!(
        "board: {}: the program in this file is none of the versions the profile knows, so its timer interrupt is not \
         set up and it may stop as \"stuck\". Changed menu text or moved partitions are fine; a changed program is not",
        board.id
    );
    Ok(())
}

/// A machine at the reset address on the image (16 MiB), with the strict table from `--registers` or the default lookup.
pub fn machine(image: &Image) -> anyhow::Result<Machine> {
    machine_with(image, false, None)
}

/// As [`machine`] with the unknown-register mode chosen (`learn`: record, do not stop) and, if given, the EEPROM bytes
/// taking the place of `--eeprom` / `--eeprom-blank`.
pub fn machine_with(image: &Image, learn: bool, eeprom: Option<&[u8]>) -> anyhow::Result<Machine> {
    let (flash, board) = flash_and_board(image)?;
    let mut machine = bare_machine(image, learn, &flash, board.clone())?;
    if crate::timer_flag::on() {
        machine.attach_timer().map_err(|e| usage(e.to_string()))?;
        if crate::timer_flag::watchdog() {
            machine.attach_watchdog().map_err(|e| usage(e.to_string()))?;
        }
    }
    crate::pm_flags::report(&machine);
    if let Some(bytes) = eeprom {
        let part = I2cEeprom::with_image(bytes).map_err(|e| usage(format!("EEPROM image: {e}")))?;
        machine.attach_eeprom(part);
    } else if let Some(path) = &image.eeprom {
        let part = I2cEeprom::with_image(&read_file(path)?).map_err(|e| usage(format!("{}: {e}", path.display())))?;
        machine.attach_eeprom(part);
    } else if image.eeprom_blank {
        machine.attach_eeprom(I2cEeprom::default());
    } else if let Some(path) = &image.settings {
        let settings = read_settings(path)?;
        let seed = bare_machine(image, learn, &flash, board)?;
        attach_settings(&mut machine, seed, &settings).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    }
    Ok(machine)
}

/// The profile of a `--settings` option.
pub fn settings(path: Option<&Path>) -> anyhow::Result<Option<Settings>> {
    path.map(read_settings).transpose()
}

fn read_settings(path: &Path) -> anyhow::Result<Settings> {
    let named = |e: String| usage(format!("{}: {e}", path.display()));
    let text = String::from_utf8(read_file(path)?).map_err(|e| named(e.to_string()))?;
    Settings::parse(&text).map_err(|e| named(e.to_string()))
}

/// The machine of the image with nothing on the GPIO port.
fn bare_machine(image: &Image, learn: bool, flash: &[u8], board: emu_machine::Board) -> anyhow::Result<Machine> {
    let built = if image.registers.is_none() && !learn {
        Machine::from_board(flash, board)
    } else {
        let table = match &image.registers {
            Some(path) => StrictTable::load_file(path).with_context(|| format!("reading {}", path.display()))?,
            None => board.load_table().map_err(|e| usage(format!("{e} (use --registers)")))?,
        };
        Machine::with_board(flash, table, learn, board)
    };
    built.map_err(|e| usage(format!("{}: {e}", image.flash.display())))
}

/// Applies `[[offset, "hex"], ...]` to the image.
fn apply_patch(flash: &mut [u8], path: &Path) -> anyhow::Result<()> {
    let text = String::from_utf8(read_file(path)?).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    let runs: Vec<(usize, String)> =
        serde_json::from_str(&text).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    for (offset, hex) in runs {
        let bytes = (0..hex.len() / 2)
            .map(|i| hex.get(2 * i..2 * i + 2).and_then(|h| u8::from_str_radix(h, 16).ok()))
            .collect::<Option<Vec<u8>>>()
            .ok_or_else(|| usage(format!("{}: bad hex at offset {offset:#x}", path.display())))?;
        let place = flash
            .get_mut(offset..offset + bytes.len())
            .ok_or_else(|| usage(format!("{}: patch at {offset:#x} is outside the image", path.display())))?;
        place.copy_from_slice(&bytes);
    }
    Ok(())
}
