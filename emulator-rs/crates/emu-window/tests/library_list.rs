//! The firmware list over several search roots: depth caps, de-duplication, precise reasons, and the real repository's
//! default roots (skips when the images are absent). Temp folders only; nothing under the repository is written.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::embedded;
use emu_window::library::{MAX_DEPTH, Root, default_roots, scan_roots};
use std::io::{Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("window_lib_{name}_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn image_of(board: &str, path: &Path) {
    let b = embedded(board).unwrap();
    let mut f = std::fs::File::create(path).unwrap();
    f.set_len(u64::from(b.flash.present)).unwrap();
    for c in &b.identify.checks {
        f.seek(SeekFrom::Start(u64::from(c.at))).unwrap();
        f.write_all(&c.bytes).unwrap();
    }
}

fn root(d: &Path, depth: u8) -> Root {
    Root { dir: d.to_path_buf(), depth }
}

#[test]
fn depth_is_per_root_and_capped_at_two() {
    let d = dir("depth");
    let deep = d.join("a").join("b").join("c");
    std::fs::create_dir_all(&deep).unwrap();
    for (p, n) in
        [(d.clone(), "top.bin"), (d.join("a"), "one.bin"), (d.join("a").join("b"), "two.bin"), (deep, "three.bin")]
    {
        std::fs::write(p.join(n), b"x").unwrap();
    }
    let names = |depth| scan_roots(&[root(&d, depth)]).into_iter().map(|c| c.name).collect::<Vec<_>>();
    assert_eq!(names(0), ["top.bin"]);
    assert_eq!(names(1), ["one.bin", "top.bin"]);
    assert_eq!(names(2), ["one.bin", "top.bin", "two.bin"]);
    assert_eq!(names(9), names(MAX_DEPTH), "a larger depth is capped");
}

#[test]
fn the_same_file_reached_twice_and_a_copy_are_listed_once_but_two_dumps_stay_two() {
    let d = dir("dedupe");
    std::fs::create_dir_all(d.join("sub")).unwrap();
    image_of("dell-up2718q", &d.join("dump-1.bin"));
    image_of("dell-up2718q", &d.join("sub").join("dump-1.bin")); // a copy: same name, size and identity bytes
    image_of("dell-up2718q", &d.join("dump-2.bin")); // another name: kept
    let found = scan_roots(&[root(&d, 1), root(&d, 0), root(&d.join("sub"), 0)]);
    let names: Vec<_> = found.iter().map(|c| c.name.as_str()).collect();
    assert_eq!(names, ["dump-1.bin", "dump-2.bin"]);
    assert!(found.iter().all(|c| c.runnable && c.board.as_deref() == Some("dell-up2718q")));
}

#[test]
fn every_greyed_image_says_why() {
    let d = dir("why");
    std::fs::write(d.join("tiny.bin"), b"x").unwrap();
    // a Dell-sized file whose identity bytes are not any profile's: no profile for this board
    let f = std::fs::File::create(d.join("other.bin")).unwrap();
    f.set_len(u64::from(embedded("dell-up2718q").unwrap().flash.present)).unwrap();
    std::fs::write(d.join("notes.txt"), b"x").unwrap();
    std::fs::write(d.join("fw.zip"), b"PK").unwrap();
    let found = scan_roots(&[root(&d, 0)]);
    assert_eq!(found.len(), 2);
    let get = |n: &str| found.iter().find(|c| c.name == n).unwrap();
    assert!(get("tiny.bin").note.starts_with("size not accepted"), "{}", get("tiny.bin").note);
    let other = get("other.bin");
    assert!(other.note.starts_with("identity range mismatch: no profile for this board"), "{}", other.note);
    assert!(other.label().contains("other.bin") && other.label().contains("no profile for this board"));
    assert!(!other.runnable && other.board.is_none());
}

#[test]
fn default_roots_are_the_repository_top_level_and_the_library() {
    let d = dir("defaults");
    std::fs::create_dir_all(d.join("firmware-library").join("extracted")).unwrap();
    std::fs::create_dir_all(d.join("emulator-rs").join("x")).unwrap();
    let r = default_roots(&d.join("emulator-rs").join("x"));
    let got: Vec<(PathBuf, u8)> = r.into_iter().map(|r| (r.dir, r.depth)).collect();
    assert_eq!(got, [(d.clone(), 0), (d.join("firmware-library"), 2),]);
    assert!(default_roots(Path::new("/nonexistent/folder")).is_empty());
}

#[test]
fn the_real_repository_lists_what_the_emulator_can_run_and_says_why_for_the_rest() {
    let here = Path::new(env!("CARGO_MANIFEST_DIR"));
    let roots = default_roots(here);
    if roots.is_empty() {
        eprintln!("skipped: no firmware-library above the crate");
        return;
    }
    let found = scan_roots(&roots);
    for c in &found {
        eprintln!("{}", c.label());
        assert!(c.runnable || !c.note.is_empty(), "{}: greyed without a reason", c.name);
    }
    assert!(found.iter().all(|c| c.path.extension().is_some_and(|e| e.eq_ignore_ascii_case("bin"))));
}
