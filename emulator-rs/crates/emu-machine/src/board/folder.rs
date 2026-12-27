//! A board of the user's own: a folder with the profile and the files beside it, used without a rebuild.
//!
//! * `emulator.json`: the `emu.board/1` profile (required), and the register tables it names;
//! * `ddc.json`: where the firmware keeps its DDC messages;
//! * `osd.json`: the menu map;
//! * `sources.json`: the video inputs.
//!
//! A folder may not use the id of a built-in board, and the profile may not name a table outside the folder. The lists of
//! refused registers and of the partitions a menu map may open are code: a folder cannot change them.

use super::{Board, embedded, embedded_ids};
use emu_core::{EmuError, EmuResult};
use std::path::{Component, Path, PathBuf};

/// The profile's name in a board folder.
const PROFILE_FILE: &str = "emulator.json";
/// The environment variable with the folders that hold board folders (separated like `PATH`).
const BOARDS_ENV: &str = "MSTAR_BOARDS";

fn bad(text: String) -> EmuError {
    EmuError::InvalidArgument(text)
}

/// A path that stays inside the folder it is joined to.
fn is_inside(name: &str) -> bool {
    Path::new(name).components().all(|c| matches!(c, Component::Normal(_) | Component::CurDir))
}

impl Board {
    /// Reads a board folder.
    ///
    /// # Errors
    /// `InvalidArgument` for a missing or invalid profile, the id of a built-in board, or a table path that leaves the folder.
    pub fn load_dir(dir: &Path) -> EmuResult<Self> {
        let mut board = Self::load_file(&dir.join(PROFILE_FILE))?;
        if embedded_ids().contains(&board.id.as_str()) {
            return Err(bad(format!(
                "{}: {:?} is the id of a built-in board; choose another",
                dir.display(),
                board.id
            )));
        }
        for name in std::iter::once(&board.registers.file).chain(&board.registers.extra) {
            // A table of the built-in base (`extends`) is fine; it comes from the binary.
            if super::registry::table_text(name).is_none() && !is_inside(name) {
                return Err(bad(format!("{}: register table {name:?} is outside the folder", dir.display())));
            }
        }
        board.in_folder = true;
        Ok(board)
    }

    /// A built-in id, a board folder, a profile file, or the name of a folder in one of the [`BOARDS_ENV`] folders.
    ///
    /// # Errors
    /// `InvalidArgument` when nothing of that name is found, or it does not load.
    pub fn find(name: &str) -> EmuResult<Self> {
        let roots: Vec<PathBuf> = std::env::var_os(BOARDS_ENV).iter().flat_map(std::env::split_paths).collect();
        Self::find_in(name, &roots)
    }

    /// [`Board::find`] with the folders given.
    ///
    /// # Errors
    /// As [`Board::find`].
    pub fn find_in(name: &str, roots: &[PathBuf]) -> EmuResult<Self> {
        if embedded_ids().contains(&name) {
            return embedded(name);
        }
        let path = Path::new(name);
        if path.is_dir() {
            return Self::load_dir(path);
        }
        if path.is_file() {
            return Self::load_file(path);
        }
        if is_inside(name)
            && let Some(dir) = roots.iter().map(|r| r.join(name)).find(|d| d.join(PROFILE_FILE).is_file())
        {
            return Self::load_dir(&dir);
        }
        let known = embedded_ids().join(", ");
        Err(bad(format!(
            "unknown board {name:?}: not a built-in one ({known}), not a board folder or profile file, and not in a folder of {BOARDS_ENV}"
        )))
    }

    /// True for a board read by [`Board::load_dir`].
    #[must_use]
    pub const fn in_folder(&self) -> bool {
        self.in_folder
    }

    /// The text of a file beside the profile of a folder board (`ddc.json`); `None` if the folder has none, or the board
    /// does not come from a folder.
    ///
    /// # Errors
    /// `InvalidArgument` if the file is there but cannot be read.
    pub fn side(&self, file: &str) -> EmuResult<Option<String>> {
        let Some(path) = self.base_dir().filter(|_| self.in_folder).map(|d| d.join(file)) else { return Ok(None) };
        if !path.exists() {
            return Ok(None);
        }
        std::fs::read_to_string(&path).map(Some).map_err(|e| bad(format!("cannot read {}: {e}", path.display())))
    }

    /// What a tool says when it needs a group of facts this board does not have.
    #[must_use]
    pub fn not_yet(&self, what: &str, file: &str) -> String {
        if self.in_folder {
            format!("{} has no {what} yet: add {file} to its folder", self.id)
        } else {
            format!("{} has no {what} yet ({file})", self.id)
        }
    }
}
