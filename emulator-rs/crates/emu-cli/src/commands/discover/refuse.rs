//! What `emu discover` says about a file it cannot run: not for this chip, no board file yet, or the wrong board file.

use super::next::{free, join};
use crate::errors::usage;
use emu_machine::{Board, Decision};
use std::path::Path;

/// The chip string is looked for in the boot loader only.
const BOOT_AREA: usize = 0x1_0000;
const POETRY: &str = "  (installed with Poetry? put `poetry run` in front of mstarfw)\n";

fn has_table(flash: &[u8]) -> bool {
    mstar_image::find_table(flash).is_ok()
}

fn has_chip(flash: &[u8]) -> bool {
    flash.get(..flash.len().min(BOOT_AREA)).unwrap_or(flash).windows(5).any(|w| w == b"MST9U")
}

/// The text if no built-in board file matches; `None` if one does (or several: `board::resolve` says so).
pub fn unknown_file(path: &Path, flash: &[u8]) -> anyhow::Result<Option<String>> {
    match Board::detect_embedded(flash).map_err(|e| usage(e.to_string()))? {
        Decision::Unknown(_) if has_table(flash) => Ok(Some(format!(
            "How far: nowhere. The file was not run.\nWhy: it is laid out like MStar firmware, but no board file matches it: a monitor nobody has added yet.\n{}",
            draft(path)
        ))),
        Decision::Unknown(_) => Ok(Some(not_readable(path, flash))),
        Decision::Matched(_) | Decision::Ambiguous(_) => Ok(None),
    }
}

/// The text if the machine cannot be built from the file and the named board file.
pub fn does_not_fit(path: &Path, flash: &[u8], why: &str) -> String {
    if !has_table(flash) {
        return not_readable(path, flash);
    }
    format!(
        "How far: nowhere. The file was not run.\nWhy: the file and the board file do not belong together ({why}).\n{}",
        draft(path)
    )
}

fn draft(path: &Path) -> String {
    let words =
        ["mstarfw", "board", "new", &path.display().to_string(), "--into", &free(Path::new(""), "my-board", "")];
    format!("Next: make a board file from it:\n  {}\n{POETRY}", join(&words.map(str::to_owned)))
}

fn not_readable(path: &Path, flash: &[u8]) -> String {
    let what = if has_chip(flash) {
        "it names an MST9U chip, but the table of parts that every readable firmware image has is missing. It may be only a part, or packed."
    } else {
        "nothing in it says that it is for an MStar MST9U chip: no table of parts and no chip name in its boot loader. It may be for another chip, or packed."
    };
    let words = ["mstarfw", "triage", &path.display().to_string()].map(str::to_owned);
    format!(
        "How far: nowhere. The file was not run.\nWhy: {what}\nNext: see what the file is:\n  {}\n{POETRY}",
        join(&words)
    )
}
