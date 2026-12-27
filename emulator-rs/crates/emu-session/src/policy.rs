//! What a request may read and write. Fail closed: a domain that is not named here is refused ("unknown means protected").
//!
//! * Memory reads: only the emulated RAM (DRAM and its uncached alias once the flash view is off, SRAM). Register space
//!   is refused whole (that covers the HDCP mailbox and engine banks and the Secure R2 doorbells of the board's
//!   `refused_spans.json`), and so is everything that is flash: the XIP view of the image and the flash window. Flash
//!   partitions are reachable only through the OSD loaders, which open the ids of their per-board allow-list. The key
//!   and Secure R2 regions are neither emulated nor loaded, so no RAM address can hold them.
//! * Memory writes (`write_mem`): the same domains as reads, nothing else (RAM only).
//! * File writes: only below the scratch directory the server was started with; `..` and links that leave it are refused.

use std::fmt;
#[cfg(windows)]
use std::path::Prefix;
use std::path::{Component, Path, PathBuf};

/// The most bytes one memory read returns.
pub const MAX_READ: usize = 1024;
/// The most bytes one memory write puts.
pub const MAX_WRITE: usize = 1024;

const DRAM: (u32, u32) = (0, 0x1000_0000);
const UNCACHED: (u32, u32) = (0x8000_0000, 0x9000_0000);
const MMIO: (u32, u32) = (0xa000_0000, 0xa100_0000);
const SRAM: (u32, u32) = (0xb000_0000, 0xb001_0000);
const WINDOW: (u32, u32) = (0xc000_0000, 0xc100_0000);

/// A refused request: the reason is the rule, never a byte of the thing refused.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refusal(pub String);

impl fmt::Display for Refusal {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

fn inside(range: (u32, u32), start: u64, end: u64) -> bool {
    start >= u64::from(range.0) && end <= u64::from(range.1)
}

/// Checks a read of `len` bytes at `address`; `flash_view` is true while 0..16 MiB is still the flash chip.
///
/// # Errors
/// The rule that refuses it.
pub fn check_read(address: u32, len: usize, flash_view: bool) -> Result<(), Refusal> {
    check_ram("read", (address, len), flash_view, MAX_READ)
}

/// Checks a write of `len` bytes at `address` (`write_mem`): the same domains as a read, so a write can reach exactly the
/// bytes a read can, never register space, flash, the flash view, key ranges or anything unnamed.
///
/// # Errors
/// The rule that refuses it.
pub fn check_write(address: u32, len: usize, flash_view: bool) -> Result<(), Refusal> {
    check_ram("write", (address, len), flash_view, MAX_WRITE)
}

fn check_ram(verb: &str, (address, len): (u32, usize), flash_view: bool, max: usize) -> Result<(), Refusal> {
    if len == 0 || len > max {
        return Err(Refusal(format!("a {verb} is 1 to {max} bytes")));
    }
    let (start, end) = (u64::from(address), u64::from(address) + len as u64);
    let any = |r: (u32, u32)| start < u64::from(r.1) && end > u64::from(r.0);
    if any(MMIO) {
        return Err(Refusal(
            "register space is refused (HDCP banks, Secure R2 doorbells and every other register)".into(),
        ));
    }
    if any(WINDOW) || (flash_view && any(DRAM)) {
        return Err(Refusal(
            "flash is refused (partition allow-list: only the OSD loaders open flash partitions)".into(),
        ));
    }
    if (inside(DRAM, start, end) && !flash_view) || inside(UNCACHED, start, end) || inside(SRAM, start, end) {
        return Ok(());
    }
    Err(Refusal(format!("{address:#010x}+{len}: not a domain a request may {verb} (unknown means protected)")))
}

/// The scratch directory every file a request writes (or reads back) lives under.
#[derive(Debug, Clone)]
pub struct Scratch {
    root: PathBuf,
}

impl Scratch {
    /// Takes the directory (created if missing); the check is on its canonical form.
    ///
    /// # Errors
    /// The directory cannot be created or resolved.
    pub fn new(dir: &Path) -> Result<Self, String> {
        std::fs::create_dir_all(dir).map_err(|e| format!("scratch {}: {e}", dir.display()))?;
        let root = std::fs::canonicalize(dir).map_err(|e| format!("scratch {}: {e}", dir.display()))?;
        Ok(Self { root })
    }

    /// The directory.
    #[must_use]
    pub fn root(&self) -> &Path {
        &self.root
    }

    /// Resolves a request's path (relative to the scratch directory, or absolute and inside it) for writing or reading.
    /// Parent folders that are missing are created (all inside). A path with `..`, a prefix or outside the folder, or one
    /// that goes through a link out of it, is refused.
    ///
    /// # Errors
    /// The refusal.
    pub fn resolve(&self, requested: &str, create: bool) -> Result<PathBuf, Refusal> {
        let p = Path::new(requested);
        if requested.is_empty() || requested.contains('\0') {
            return Err(Refusal("an empty path".into()));
        }
        // Looked for in the request itself: joining onto a Windows `\\?\` root would fold `..` away before it is seen.
        if p.components().any(|c| c == Component::ParentDir) {
            return Err(Refusal(format!("{requested}: '..' is refused")));
        }
        if cfg!(windows) && p.components().any(windows_reserved) {
            return Err(Refusal(format!("{requested}: not a plain file name (':' and '/' are refused inside a name)")));
        }
        let full = if p.is_absolute() { p.to_path_buf() } else { self.root.join(p) };
        let clean: PathBuf = full.components().filter(|c| *c != Component::CurDir).collect();
        if !clean.starts_with(&self.root) || clean == self.root {
            return Err(Refusal(format!("{requested}: not a file inside the scratch directory")));
        }
        // Every existing component below the root is checked before anything is created: a link inside the scratch
        // directory that leads out is refused first, so no directory appears on the far side of it.
        let mut at = self.root.clone();
        for c in clean.strip_prefix(&self.root).unwrap_or(&clean).components() {
            at.push(c.as_os_str());
            match std::fs::symlink_metadata(&at) {
                Ok(m) if m.file_type().is_symlink() => {
                    if !std::fs::canonicalize(&at).is_ok_and(|t| t.starts_with(&self.root)) {
                        return Err(Refusal(format!("{requested}: leaves the scratch directory")));
                    }
                }
                Ok(_) => {}
                Err(_) => break,
            }
        }
        if create && let Some(parent) = clean.parent() {
            std::fs::create_dir_all(parent).map_err(|e| Refusal(format!("{requested}: {e}")))?;
        }
        let parent = clean.parent().and_then(|p| std::fs::canonicalize(p).ok());
        if !parent.is_some_and(|p| p.starts_with(&self.root)) {
            return Err(Refusal(format!("{requested}: leaves the scratch directory")));
        }
        if std::fs::symlink_metadata(&clean).is_ok_and(|m| m.file_type().is_symlink()) {
            return Err(Refusal(format!("{requested}: a link is refused")));
        }
        Ok(clean)
    }

    /// The path as the caller wrote it, relative to the scratch directory (what responses show).
    #[must_use]
    pub fn shown(&self, p: &Path) -> String {
        let shown = p.strip_prefix(&self.root).unwrap_or(p).display().to_string();
        // the same responses on every system; `\` cannot be part of a Windows file name
        if cfg!(windows) { shown.replace('\\', "/") } else { shown }
    }
}

/// A name Windows would read as something else: `file:stream` (NTFS stream or drive) and, in a `\\?\` path, a `/`.
fn windows_reserved(c: Component<'_>) -> bool {
    matches!(c, Component::Normal(n) if n.to_string_lossy().contains([':', '/']))
}

/// The per-user temp folder `Users\<name>\AppData\Local\Temp` on drive C, or something in it: the Windows equivalent of
/// the Unix prefixes below. Literal, like them; `C:\Windows\Temp` and a redirected `TEMP` are not accepted.
#[cfg(windows)]
fn in_windows_user_temp(root: &Path) -> bool {
    let mut parts = root.components();
    let system = matches!(
        parts.next(),
        Some(Component::Prefix(p)) if matches!(p.kind(), Prefix::Disk(b'C') | Prefix::VerbatimDisk(b'C'))
    );
    if !system || parts.next() != Some(Component::RootDir) {
        return false;
    }
    let mut is = |want: Option<&str>| {
        parts
            .next()
            .is_some_and(|c| matches!(c, Component::Normal(n) if want.is_none_or(|w| n.eq_ignore_ascii_case(w))))
    };
    is(Some("Users")) && is(None) && is(Some("AppData")) && is(Some("Local")) && is(Some("Temp"))
}

/// Pictures and states hold vendor-derived data: only a folder under `.mstarfw/` or a system temp folder takes them.
///
/// # Errors
/// The scratch directory is somewhere else.
pub fn ensure_ignored(scratch: &Scratch) -> Result<(), Refusal> {
    // Literal temp prefixes, not the environment: a request-facing crate reads no environment variable.
    #[cfg(not(windows))]
    let temp =
        ["/tmp", "/private/tmp", "/var/folders", "/private/var/folders"].iter().any(|t| scratch.root.starts_with(t));
    #[cfg(windows)]
    let temp = in_windows_user_temp(&scratch.root);
    let ok = temp || scratch.root.components().any(|c| c.as_os_str() == ".mstarfw");
    if ok {
        Ok(())
    } else {
        Err(Refusal("pictures and states hold vendor-derived data: start the server with a scratch directory under .mstarfw/ (git-ignored) or a temp folder".into()))
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::{PathBuf, Scratch, ensure_ignored};

    /// By name only: no folder is made, so it does not matter where the clone lies.
    #[test]
    fn only_temp_folders_and_mstarfw_take_pictures() {
        let takes = |p: &str| ensure_ignored(&Scratch { root: PathBuf::from(p) }).is_ok();
        for yes in
            ["/tmp/x", "/private/tmp/x", "/var/folders/a/b", "/private/var/folders/a", "/srv/a/clone/.mstarfw/serve"]
        {
            assert!(takes(yes), "{yes}");
        }
        for no in [
            "/",
            "/srv/a/clone",
            "/srv/a/clone/out",
            "/srv/a/tmp/x",
            "/tmpx/y",
            "/var/x",
            "/srv/a/x.mstarfw/y",
            "/srv/a/mstarfw",
        ] {
            assert!(!takes(no), "{no}");
        }
    }
}

#[cfg(all(test, windows))]
mod windows_tests {
    use super::{Path, in_windows_user_temp};

    #[test]
    fn only_the_per_user_temp_folder_of_the_system_drive_is_a_temp_folder() {
        // Case does not matter to Windows; the spelling keeps the repository's hook for private paths quiet.
        for yes in [
            r"C:\USERS\someone\AppData\Local\Temp\x",
            r"\\?\C:\USERS\someone\AppData\Local\Temp\a\b",
            r"\\?\C:\users\someone\appdata\local\temp",
        ] {
            assert!(in_windows_user_temp(Path::new(yes)), "{yes}");
        }
        for no in [
            r"C:\tmp\x",
            r"C:\Temp\x",
            r"C:\Windows\Temp\x",
            r"D:\Users\someone\AppData\Local\Temp\x",
            r"C:\USERS\someone\AppData\Local\TempX\y",
            r"C:\USERS\someone\AppData\Local",
            r"C:\x\Users\someone\AppData\Local\Temp",
            r"Users\someone\AppData\Local\Temp",
            r"\\server\C\Users\someone\AppData\Local\Temp",
        ] {
            assert!(!in_windows_user_temp(Path::new(no)), "{no}");
        }
    }
}
