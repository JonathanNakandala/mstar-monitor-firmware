//! Where the flight recorder's files live and what the loop keeps for rewinding: the rolling checkpoints in memory,
//! the numbered save slots and the halt snapshots and reports on disk, and the short log of what the loop did. The folder is
//! always under a `.mstarfw` (git-ignored: a state is memory of the vendor image) or the system temp folder (tests); the
//! folder gets a `.gitignore` of `*` of its own.

use crate::sim::Checkpoint;
use std::collections::VecDeque;
use std::path::{Path, PathBuf};

/// Checkpoints kept in memory at most.
pub const AUTO_KEEP: usize = 6;
/// Lines of the loop's own log kept for the report.
const RECENT: usize = 200;
/// Save slots (1 to 9).
pub const SLOTS: u8 = 9;

/// The rolling checkpoints, the slots, the log lines and the output folder.
#[derive(Debug)]
pub struct Store {
    dir: Option<PathBuf>,
    /// Ticks between automatic checkpoints (0: off).
    pub auto_every: u32,
    /// Newest last; the flag marks one taken just before an input (the last to be dropped).
    pub(crate) auto: VecDeque<(Checkpoint, bool)>,
    last_auto: Option<u32>,
    /// The slot F5 and F9 use.
    pub slot: u8,
    recent: VecDeque<String>,
    /// No checkpoint is taken while a state is being put back.
    pub(crate) hold: bool,
}

impl Default for Store {
    fn default() -> Self {
        Self {
            dir: None,
            auto_every: 5000,
            auto: VecDeque::new(),
            last_auto: None,
            slot: 1,
            recent: VecDeque::new(),
            hold: false,
        }
    }
}

/// The nearest `.mstarfw` above the working directory, with `window` under it (the folder is made when first written).
#[must_use]
pub fn default_dir() -> Option<PathBuf> {
    let cwd = std::env::current_dir().ok()?;
    cwd.ancestors().map(|d| d.join(".mstarfw")).find(|d| d.is_dir()).map(|d| d.join("window"))
}

/// The path as shown in the strip: from `.mstarfw` on, else as it is.
#[must_use]
pub fn shown(p: &Path) -> String {
    let parts: Vec<_> = p.components().collect();
    let at = parts.iter().position(|c| c.as_os_str() == ".mstarfw");
    at.map_or_else(
        || p.display().to_string(),
        |i| parts[i..].iter().map(|c| c.as_os_str().to_string_lossy()).collect::<Vec<_>>().join("/"),
    )
}

impl Store {
    /// Uses `dir` for the files.
    ///
    /// # Errors
    /// A folder that is not under `.mstarfw` or the temp folder.
    pub fn set_dir(&mut self, dir: PathBuf) -> Result<(), String> {
        let abs = std::path::absolute(&dir).unwrap_or_else(|_| dir.clone());
        if abs.components().any(|c| c.as_os_str() == ".mstarfw") || abs.starts_with(std::env::temp_dir()) {
            self.dir = Some(dir);
            Ok(())
        } else {
            Err(format!(
                "{}: states and reports hold vendor data; use a folder under .mstarfw (git-ignored)",
                dir.display()
            ))
        }
    }

    /// The folder, if set.
    #[must_use]
    pub fn dir(&self) -> Option<&Path> {
        self.dir.as_deref()
    }

    /// Adds a line to the loop's log (what was pressed, posted, saved, halted).
    pub fn note(&mut self, line: String) {
        if self.recent.len() == RECENT {
            self.recent.pop_front();
        }
        self.recent.push_back(line);
    }

    /// The loop's log, oldest first.
    pub fn recent(&self) -> impl Iterator<Item = &String> {
        self.recent.iter()
    }

    /// True when a rolling checkpoint is due at `tick`.
    #[must_use]
    pub fn due(&self, tick: u32) -> bool {
        self.auto_every > 0 && !self.hold && self.last_auto.is_none_or(|t| tick.wrapping_sub(t) >= self.auto_every)
    }

    /// True when the newest checkpoint is at least `gap` ticks before `tick` (before an input, a fresh one is worth it).
    #[must_use]
    pub fn older_than(&self, tick: u32, gap: u32) -> bool {
        self.auto_every > 0 && !self.hold && self.last_auto.is_none_or(|t| tick.wrapping_sub(t) >= gap)
    }

    /// Keeps a rolling checkpoint; past [`AUTO_KEEP`] the oldest periodic one goes first, then the oldest of all (those
    /// taken just before an input stay longest: they are the ones a rewind is wanted for).
    pub fn push_auto(&mut self, c: Checkpoint, before_input: bool) {
        self.last_auto = Some(c.tick);
        if self.auto.len() == AUTO_KEEP {
            let at = self.auto.iter().position(|(_, pinned)| !pinned).unwrap_or(0);
            self.auto.remove(at);
        }
        self.auto.push_back((c, before_input));
    }

    /// The state at `tick` counts as the newest checkpoint (after a rewind or a load).
    pub fn mark(&mut self, tick: u32) {
        self.last_auto = Some(tick);
    }

    /// The newest checkpoint is taken for a rewind (the one before it is next).
    pub fn pop_auto(&mut self) -> Option<Checkpoint> {
        let c = self.auto.pop_back().map(|(c, _)| c);
        self.last_auto = self.auto.back().map(|(c, _)| c.tick);
        c
    }

    fn make_dir(&self, sub: &str) -> Result<PathBuf, String> {
        let root = self.dir.as_ref().ok_or("no .mstarfw folder above the working directory: nothing written")?;
        let dir = if sub.is_empty() { root.clone() } else { root.join(sub) };
        std::fs::create_dir_all(&dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        let guard = root.join(".gitignore");
        if !guard.exists() {
            std::fs::write(&guard, "# states and reports derive from vendor firmware: never commit\n*\n")
                .map_err(|e| e.to_string())?;
        }
        Ok(dir)
    }

    /// The path of slot `n` for a run `id` (the file is not touched).
    #[must_use]
    pub fn slot_path(&self, id: &str, n: u8) -> Option<PathBuf> {
        self.dir.as_ref().map(|d| d.join("states").join(id).join(format!("slot{n}.emst")))
    }

    /// Writes `bytes` as `states/<id>/<name>`.
    ///
    /// # Errors
    /// No folder, or the write failed.
    pub fn write_state(&self, id: &str, name: &str, bytes: &[u8]) -> Result<PathBuf, String> {
        let dir = self.make_dir(&format!("states/{id}"))?;
        let path = dir.join(name);
        std::fs::write(&path, bytes).map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(path)
    }

    /// Writes the next `<prefix>_N.<ext>` (the first N not taken) in the folder.
    ///
    /// # Errors
    /// No folder, or the write failed.
    pub fn write_next(&self, prefix: &str, ext: &str, bytes: &[u8]) -> Result<PathBuf, String> {
        let dir = self.make_dir("")?;
        let path = (1..100_000)
            .map(|n| dir.join(format!("{prefix}_{n}.{ext}")))
            .find(|p| !p.exists())
            .ok_or("too many files")?;
        std::fs::write(&path, bytes).map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(path)
    }

    /// Writes the next `halt_N.emst` for a run `id` under `states/<id>/`.
    ///
    /// # Errors
    /// As [`Store::write_state`].
    pub fn write_halt_state(&self, id: &str, bytes: &[u8]) -> Result<PathBuf, String> {
        let dir = self.make_dir(&format!("states/{id}"))?;
        let path =
            (1..100_000).map(|n| dir.join(format!("halt_{n}.emst"))).find(|p| !p.exists()).ok_or("too many files")?;
        std::fs::write(&path, bytes).map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(path)
    }
}
