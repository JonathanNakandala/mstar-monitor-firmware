//! Using a profile: reading a profile file, padding a short dump, finding the register table.

use super::Board;
use crate::boot::registers_path;
use emu_bus::{Kind, StrictTable};
use emu_core::{EmuError, EmuResult};
use std::path::Path;

const DELL_TABLE: &str = "emulator-rs/data/boards/dell-up2718q/registers.json";

impl Board {
    /// Reads a profile file. A relative register table path is later resolved against the file's directory.
    ///
    /// # Errors
    /// `InvalidArgument` if the file cannot be read or the profile does not validate.
    pub fn load_file(path: &Path) -> EmuResult<Self> {
        let text = std::fs::read_to_string(path)
            .map_err(|e| EmuError::InvalidArgument(format!("cannot read {}: {e}", path.display())))?;
        let mut board = Self::parse(&text)?;
        board.base_dir = path.parent().map(Path::to_path_buf);
        Ok(board)
    }

    /// The image padded to the chip size with the fill byte, if it is at least `flash.present` bytes and shorter than the
    /// chip (a dump or an update image of any length in between); `None` means use the image as it is (the map then
    /// refuses a wrong length).
    #[must_use]
    pub fn padded(&self, image: &[u8]) -> Option<Vec<u8>> {
        let (size, present) = (self.flash.size as usize, self.flash.present as usize);
        if image.len() < present || image.len() >= size {
            return None;
        }
        let mut out = vec![self.flash.fill; size];
        out.get_mut(..image.len())?.copy_from_slice(image);
        Some(out)
    }

    /// The strict register table of this board: the embedded text, the Dell `registers.json` (found as
    /// [`registers_path`] does), or the profile's table path relative to the profile file.
    ///
    /// # Errors
    /// `InvalidImage` if the table cannot be found or parsed.
    pub fn load_table(&self) -> EmuResult<StrictTable> {
        let mut table = self.table_at(&self.registers.file)?;
        for extra in &self.registers.extra {
            let more = self.table_at(extra)?;
            for addr in more.addresses().collect::<Vec<_>>() {
                let Some(e) = more.get(addr) else { continue };
                // A row the base table lacks keeps its own phase and assumed-zero flag; a row both have keeps the base's.
                let fresh = table.get(addr).is_none();
                for kind in [Kind::Read, Kind::Write] {
                    if e.access.allows(kind) {
                        table.learn(addr, kind, &e.phase);
                    }
                }
                if fresh {
                    table.adopt_meta(addr, &e.phase, e.assumed_zero);
                }
            }
        }
        Ok(table)
    }

    /// The text of every register table the profile names, as [`Board::load_table`] finds them (for the cache key: an
    /// edit of a table must change it).
    pub(crate) fn table_bytes(&self) -> EmuResult<Vec<u8>> {
        let mut out = Vec::new();
        for name in std::iter::once(&self.registers.file).chain(&self.registers.extra) {
            if let Some(text) = super::registry::table_text(name).filter(|_| !self.has_own(name)) {
                out.extend_from_slice(text.as_bytes());
                continue;
            }
            let path = if name == DELL_TABLE && !self.has_own(name) {
                registers_path()
            } else {
                Some(self.base_dir.as_deref().map_or_else(|| Path::new(name).to_path_buf(), |d| d.join(name)))
            };
            let path = path.ok_or_else(|| EmuError::InvalidImage(format!("register table {name} not found")))?;
            out.extend(
                emu_core::dump::read(&path).map_err(|e| EmuError::InvalidImage(format!("{}: {e}", path.display())))?,
            );
        }
        Ok(out)
    }

    /// True if the board's folder holds its own table of this name: it goes before a built-in one.
    fn has_own(&self, name: &str) -> bool {
        self.in_folder() && self.base_dir().is_some_and(|d| d.join(name).is_file())
    }

    /// One table by the path a profile writes: embedded, the Dell repository file, or relative to the profile file.
    fn table_at(&self, name: &str) -> EmuResult<StrictTable> {
        if let Some(text) = super::registry::table_text(name).filter(|_| !self.has_own(name)) {
            return StrictTable::load(text);
        }
        if name == DELL_TABLE && !self.has_own(name) {
            let path = registers_path().ok_or_else(|| {
                EmuError::InvalidImage(
                    "registers.json not found: expected emulator-rs/data/boards/dell-up2718q/registers.json (set EMU_REGISTERS_JSON or run inside the repository)".into(),
                )
            })?;
            return StrictTable::load_file(&path);
        }
        let file = Path::new(name);
        let path = self.base_dir.as_deref().map_or_else(|| file.to_path_buf(), |d| d.join(file));
        StrictTable::load_file(&path)
    }
}
