//! The screenshot key: the window frame as a PNG, only ever under a `.mstarfw/` folder (git-ignored: the picture holds
//! vendor art). The folder is the nearest `.mstarfw` above the working directory; without one nothing is written.

use emu_osd::render::dump;
use emu_window::frame::Frame;
use std::path::PathBuf;

fn folder() -> Option<PathBuf> {
    let cwd = std::env::current_dir().ok()?;
    cwd.ancestors().map(|d| d.join(".mstarfw")).find(|d| d.is_dir()).map(|d| d.join("osd5").join("shots"))
}

/// Writes `f` as `shot_N.png` (the first N not taken) and returns the path.
///
/// # Errors
/// No `.mstarfw` folder above the working directory, or the write failed.
pub(crate) fn save(f: &Frame) -> Result<PathBuf, String> {
    let dir = folder().ok_or("no .mstarfw folder above the working directory: nothing written")?;
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let path =
        (1..10_000).map(|n| dir.join(format!("shot_{n}.png"))).find(|p| !p.exists()).ok_or("too many screenshots")?;
    std::fs::write(&path, dump::png(&f.rgba(), f.w, f.h)).map_err(|e| e.to_string())?;
    Ok(path)
}
