//! Default tier: what a request may read and where it may write.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::Dir;
use emu_session::policy::{MAX_READ, Scratch, check_read, ensure_ignored};

#[test]
fn only_ram_can_be_read_and_unknown_means_refused() {
    // flash view (before the loader remaps it): the low 256 MiB is the flash chip
    assert!(check_read(0x0, 16, true).is_err());
    assert!(check_read(0x0010_0000, 16, true).is_err());
    // after the remap the same addresses are DRAM
    assert!(check_read(0x0010_0000, 16, false).is_ok());
    assert!(check_read(0x0fff_fff0, 16, false).is_ok());
    assert!(check_read(0x0fff_fff0, 17, false).is_err(), "past the end of DRAM");
    assert!(check_read(0x8000_0000, 16, true).is_ok(), "the uncached alias is DRAM, never flash");
    assert!(check_read(0xb000_0000, 16, true).is_ok());
    assert!(check_read(0xb000_fff0, 17, true).is_err());
    // registers (HDCP banks, Secure R2 doorbells), the flash window, and every address nothing names
    for a in [0xa000_0000u32, 0xa010_3300, 0xa010_0544, 0xa017_0200, 0xa0ff_ffff] {
        assert!(check_read(a, 1, false).is_err(), "{a:#x}");
    }
    assert!(check_read(0xa000_0000 - 2, 4, false).is_err(), "a read that reaches into register space");
    assert!(check_read(0xc000_0000, 4, false).is_err());
    for a in [0x1000_0000u32, 0x9000_0000, 0xb001_0000, 0xd000_0000, 0xffff_fff0] {
        assert!(check_read(a, 4, false).is_err(), "{a:#x}");
    }
    assert!(check_read(0xffff_fffe, 4, false).is_err(), "no wrap");
    assert!(check_read(0xb000_0000, 0, false).is_err() && check_read(0xb000_0000, MAX_READ + 1, false).is_err());
    assert!(check_read(0xb000_0000, MAX_READ, false).is_ok());
}

#[test]
fn files_are_only_inside_the_scratch_folder() {
    let dir = Dir::new("scratch");
    let s = Scratch::new(&dir.0.join("s")).unwrap();
    let ok = s.resolve("a/b.png", true).unwrap();
    assert!(ok.starts_with(s.root()) && ok.parent().unwrap().is_dir(), "parent folders are made, inside");
    assert_eq!(s.shown(&ok), "a/b.png");
    assert!(s.resolve("./c.bin", true).is_ok());
    assert!(s.resolve(ok.to_str().unwrap(), false).is_ok(), "an absolute path inside is fine");
    for bad in ["", "..", "../x", "a/../../x", "a/../x", "/etc/passwd", "/tmp/x", "a/\0b"] {
        assert!(s.resolve(bad, true).is_err(), "{bad:?}");
    }
    assert!(s.resolve(s.root().to_str().unwrap(), true).is_err(), "the folder itself is not a file");
    assert!(!dir.0.join("x").exists() && !dir.0.join("etc").exists());
}

#[cfg(unix)]
#[test]
fn a_link_cannot_lead_out() {
    let dir = Dir::new("links");
    let outside = dir.0.join("outside");
    std::fs::create_dir_all(&outside).unwrap();
    let s = Scratch::new(&dir.0.join("s")).unwrap();
    std::os::unix::fs::symlink(&outside, s.root().join("dirlink")).unwrap();
    std::os::unix::fs::symlink(outside.join("target"), s.root().join("filelink")).unwrap();
    assert!(s.resolve("dirlink/x.png", true).is_err(), "a folder link out");
    assert!(s.resolve("filelink", true).is_err(), "a file link");
    assert!(std::fs::read_dir(&outside).unwrap().next().is_none());
}

/// A junction needs no privilege, unlike a symbolic link, so it is the usual way out of a folder on Windows.
#[cfg(windows)]
#[test]
fn a_junction_cannot_lead_out() {
    let dir = Dir::new("junctions");
    let outside = dir.0.join("outside");
    std::fs::create_dir_all(&outside).unwrap();
    let s = Scratch::new(&dir.0.join("s")).unwrap();
    // mklink does not take the `\\?\` form
    let link = dir.0.join("s").join("dirlink");
    let made =
        std::process::Command::new("cmd").args(["/c", "mklink", "/J"]).arg(&link).arg(&outside).output().unwrap();
    assert!(made.status.success(), "mklink /J");
    assert!(s.resolve("dirlink/x.png", true).is_err(), "a junction out");
    assert!(s.resolve("dirlink", false).is_err(), "the junction itself");
    assert!(std::fs::read_dir(&outside).unwrap().next().is_none());
    std::fs::remove_dir(&link).unwrap();
}

#[cfg(windows)]
#[test]
fn windows_spellings_that_leave_or_hide_a_file_are_refused() {
    let dir = Dir::new("spellings");
    let s = Scratch::new(&dir.0.join("s")).unwrap();
    let back = format!(r"{}\a/../../x", s.root().display());
    for bad in [r"..\x", r"a\..\x", r"\x", r"C:x", r"C:\x", r"\\server\share\x", "a.png:stream", back.as_str()] {
        assert!(s.resolve(bad, true).is_err(), "{bad:?}");
    }
    assert!(!dir.0.join("x").exists());
}

#[test]
fn pictures_and_states_only_go_to_ignored_folders() {
    let dir = Dir::new("ignored");
    assert!(ensure_ignored(&Scratch::new(&dir.0.join("s")).unwrap()).is_ok(), "the temp folder");
    let marked = Scratch::new(&dir.0.join(".mstarfw/serve")).unwrap();
    assert!(ensure_ignored(&marked).is_ok());
    // neither: refused. The top of the disk, because the clone itself may lie in a temp folder; nothing is written there.
    // More places, by their names only, are in `policy.rs`.
    let top = std::env::temp_dir().ancestors().last().unwrap().to_path_buf();
    assert!(ensure_ignored(&Scratch::new(&top).unwrap()).is_err(), "{}", top.display());
}
