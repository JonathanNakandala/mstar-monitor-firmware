//! The firmware folder scan: names, sizes and identity ranges only; zip, exe and pkg are never opened.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{embedded, embedded_ids};
use emu_window::library::{identity_ranges, scan};
use std::io::{Seek, SeekFrom, Write};
use std::path::PathBuf;

fn dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("window_scan_{name}_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

/// A sparse file of the board's size with only its identity bytes written.
fn image_of(board: &str, path: &std::path::Path) {
    let b = embedded(board).unwrap();
    let mut f = std::fs::File::create(path).unwrap();
    f.set_len(u64::from(b.flash.present)).unwrap();
    for c in &b.identify.checks {
        f.seek(SeekFrom::Start(u64::from(c.at))).unwrap();
        f.write_all(&c.bytes).unwrap();
    }
}

#[test]
fn identity_ranges_stay_in_the_header_and_partition_table() {
    for id in embedded_ids() {
        let b = embedded(id).unwrap();
        for (at, len) in identity_ranges(&b) {
            // the descriptor and the partition table come before every partition: never a key or Secure R2 range
            assert!(
                at < 0x1000 || at <= b.identify.partition_table_offset,
                "{id}: check at {at:#x} is not in the header"
            );
            assert!(
                u64::from(at) + len as u64 <= u64::from(b.identify.partition_table_offset.max(0x1000)) + 0x100,
                "{id}: check {at:#x}+{len} reaches past the partition table"
            );
        }
    }
}

#[test]
fn the_scan_lists_images_and_greys_what_it_cannot_run() {
    let d = dir("mix");
    image_of("dell-up2718q", &d.join("dell.bin"));
    std::fs::write(d.join("small.bin"), b"x").unwrap();
    std::fs::write(d.join("note.txt"), b"x").unwrap();
    std::fs::write(d.join("a.zip"), b"PK").unwrap();
    std::fs::write(d.join("setup.exe"), b"MZ").unwrap();
    std::fs::create_dir(d.join("sub")).unwrap();
    image_of("dell-up2718q", &d.join("sub").join("inner.bin"));
    let found = scan(&d);
    let names: Vec<_> = found.iter().map(|c| c.name.as_str()).collect();
    assert_eq!(names, ["dell.bin", "small.bin"], "only .bin files of this folder");
    assert_eq!(found[0].board.as_deref(), Some("dell-up2718q"));
    assert!(found[0].runnable, "{:?}", found[0]);
    assert!(!found[1].runnable && found[1].board.is_none() && found[1].note.contains("size"));
}

// Unix only: the test takes read permission away with a mode, which Windows does not have.
#[cfg(unix)]
#[test]
fn an_unreadable_image_is_listed_greyed_and_zip_is_never_opened() {
    use std::os::unix::fs::PermissionsExt;
    let d = dir("perm");
    image_of("dell-up2718q", &d.join("locked.bin"));
    std::fs::set_permissions(d.join("locked.bin"), std::fs::Permissions::from_mode(0o000)).unwrap();
    std::fs::write(d.join("locked.zip"), b"PK").unwrap();
    std::fs::set_permissions(d.join("locked.zip"), std::fs::Permissions::from_mode(0o000)).unwrap();
    let found = scan(&d);
    assert_eq!(found.len(), 1, "the zip is not listed, and not opened (it could not be)");
    if found[0].note.contains("cannot open") {
        assert!(!found[0].runnable);
    } // (running as a user that ignores permissions reads it: then it is simply matched)
    for n in ["locked.bin", "locked.zip"] {
        std::fs::set_permissions(d.join(n), std::fs::Permissions::from_mode(0o644)).unwrap();
    }
}

#[test]
fn a_missing_folder_is_an_empty_list() {
    assert!(scan(std::path::Path::new("/nonexistent/boards")).is_empty());
}
