//! The firmware images of a list of search roots as a list the window can run. Std only. The scan reads file names and sizes,
//! and for a `.bin` of an accepted size only the few identity-check byte ranges of the board profiles (what
//! `Board::check_image` compares): never a whole image, never a partition. Zip, exe, pkg and every other extension are not
//! opened and not listed; sub-folders are entered only as far as a root's depth (at most 2); a file that cannot be read is listed greyed, never an error.

use crate::library_match::judge;
use emu_machine::{Board, embedded, embedded_ids};
use std::collections::HashSet;
use std::path::{Path, PathBuf};

/// One `.bin` file of the folder.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Candidate {
    /// Full path.
    pub path: PathBuf,
    /// File name.
    pub name: String,
    /// Size in bytes.
    pub size: u64,
    /// The one board profile that matched, if any.
    pub board: Option<String>,
    /// Why it cannot run, or empty.
    pub note: String,
    /// The window can run it (a board matched and the window can show it: [`crate::family`]).
    pub runnable: bool,
    /// What the window shows for this board (`text only, placeholder colours`), empty when it cannot run it.
    pub support: String,
}

/// The byte ranges (offset, length) a profile's identity rule reads.
#[must_use]
pub fn identity_ranges(b: &Board) -> Vec<(u32, usize)> {
    b.identify.checks.iter().map(|c| (c.at, c.bytes.len())).collect()
}

/// One folder to search and how many levels of sub-folders to enter (never more than [`MAX_DEPTH`]).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Root {
    /// The folder.
    pub dir: PathBuf,
    /// 0 is the folder's own files, 1 adds its sub-folders.
    pub depth: u8,
}

/// The deepest sub-folder level any root may enter.
pub const MAX_DEPTH: u8 = 2;

/// The default search roots found from `start` upwards: the top-level `.bin` files of the repository root (the folder that
/// holds `firmware-library`), and `firmware-library` with two levels of its folders.
#[must_use]
pub fn default_roots(start: &Path) -> Vec<Root> {
    let Some(repo) = start.ancestors().find(|d| d.join("firmware-library").is_dir()) else { return Vec::new() };
    let lib = repo.join("firmware-library");
    vec![Root { dir: repo.to_path_buf(), depth: 0 }, Root { dir: lib, depth: MAX_DEPTH }]
}

fn candidate(path: PathBuf, size: u64, boards: &[Board]) -> (Candidate, u64) {
    let name = path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
    let mut c =
        Candidate { path, name, size, board: None, note: String::new(), runnable: false, support: String::new() };
    let v = judge(&c.path, size, boards);
    match v.hits.len() {
        0 => c.note = v.why,
        1 => {
            let id = v.hits[0].clone();
            if let Some(s) = crate::family::support(&id) {
                c.runnable = true;
                s.label.clone_into(&mut c.support);
            } else {
                c.note = format!("no OSD map for {id} yet");
            }
            c.board = Some(id);
        }
        _ => c.note = format!("ambiguous: {}", v.hits.join(", ")),
    }
    (c, v.fingerprint)
}

fn collect(dir: &Path, depth: u8, out: &mut Vec<(PathBuf, u64)>) {
    let Ok(rd) = std::fs::read_dir(dir) else { return };
    let mut entries: Vec<_> = rd.filter_map(Result::ok).collect();
    entries.sort_by_key(std::fs::DirEntry::file_name);
    for e in entries {
        let Ok(m) = std::fs::symlink_metadata(e.path()) else { continue };
        if m.is_file() && e.path().extension().is_some_and(|x| x.eq_ignore_ascii_case("bin")) {
            out.push((e.path(), m.len()));
        } else if m.is_dir() && depth > 0 {
            collect(&e.path(), depth - 1, out);
        }
    }
}

/// The images of the `roots`, by name. A file reached twice (same real path) is listed once, and so is a copy with the same
/// name, size and identity bytes; two dumps that differ only outside the identity ranges keep their own names and stay both.
#[must_use]
pub fn scan_roots(roots: &[Root]) -> Vec<Candidate> {
    let boards: Vec<Board> = embedded_ids().into_iter().filter_map(|id| embedded(id).ok()).collect();
    let mut files = Vec::new();
    for r in roots {
        collect(&r.dir, r.depth.min(MAX_DEPTH), &mut files);
    }
    let mut seen_paths = HashSet::new();
    let mut seen_content = HashSet::new();
    let mut out = Vec::new();
    for (p, size) in files {
        if !seen_paths.insert(std::fs::canonicalize(&p).unwrap_or_else(|_| p.clone())) {
            continue;
        }
        let (c, fp) = candidate(p, size, &boards);
        if seen_content.insert((c.name.clone(), size, fp)) {
            out.push(c);
        }
    }
    out.sort_by(|a, b| a.name.cmp(&b.name).then_with(|| a.path.cmp(&b.path)));
    out
}

/// The images of `dir` (not its sub-folders), by name.
#[must_use]
pub fn scan(dir: &Path) -> Vec<Candidate> {
    scan_roots(&[Root { dir: dir.to_path_buf(), depth: 0 }])
}

impl Candidate {
    /// The menu text: name, board and size (the glyph font has no lower case, the drawn menu upper-cases it).
    #[must_use]
    pub fn label(&self) -> String {
        let kib = u32::try_from(self.size >> 10).unwrap_or(u32::MAX);
        let mib = f64::from(kib) / 1024.0;
        let board = self.board.as_deref().unwrap_or("?");
        if !self.support.is_empty() {
            format!("{} ({board} {mib:.1} MIB) - {}", self.name, self.support)
        } else if self.note.is_empty() {
            format!("{} ({board} {mib:.1} MIB)", self.name)
        } else {
            format!("{} ({board} {mib:.1} MIB) - {}", self.name, self.note)
        }
    }
}
