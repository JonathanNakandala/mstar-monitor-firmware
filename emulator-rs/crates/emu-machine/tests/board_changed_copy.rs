//! A copy with changed menu text or moved partitions is still its build: the build is then found by its `application`
//! (the packed program's CRC-32), because the descriptor's CRC word the `checks` name no longer fits.
//!
//! The first test uses a synthetic profile and image. The second needs the firmware library and skips without it.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::*;

fn profile(application: &str) -> Result<Board, emu_core::EmuError> {
    Board::parse(&format!(
        r#"{{"schema":"emu.board/1","extends":"dell-up2718q","id":"t-copy","name":"t","family":"t","soc":"MST9U4",
        "monitor":"t","builds":[{{"id":"a","checks":[{{"at":"0x40","hex":"aa"}}],{application}
        "interrupt":{{"handler":"0x2000","tick_word":"0x3000"}}}}],"notes":"x"}}"#
    ))
}

#[test]
fn a_build_is_also_found_by_its_unchanged_program() {
    // CRC-32 of "123456789" as the boot code computes it (no reflection, seed 0, no final xor).
    let b = profile(r#""application":{"at":"0x80","len":9,"crc32":"0x89a1897f"},"#).unwrap();
    let mut image = vec![0u8; 0x100];
    image[0x80..0x89].copy_from_slice(b"123456789");
    let found = b.for_image(&image).unwrap();
    assert_eq!((found.build_id.as_deref(), found.interrupt.handler), (Some("a"), Some(0x2000)), "checks do not fit");
    image[0x84] ^= 1;
    assert_eq!(b.for_image(&image).unwrap().build_id, None, "a changed program is not this build");
    image[0x40] = 0xaa;
    assert_eq!(b.for_image(&image).unwrap().build_id.as_deref(), Some("a"), "the checks still count on their own");
    assert_eq!(b.for_image(&image[..0x84]).unwrap().build_id.as_deref(), Some("a"), "a short file does not panic");
    assert!(profile(r#""application":{"at":0,"len":0,"crc32":0},"#).is_err());
    assert!(profile(r#""application":{"at":0,"len":1},"#).is_err());
}

#[test]
fn every_listed_image_is_found_after_its_descriptor_changed() {
    let Some(library) = emu_testkit::repo_file("firmware-library/mstar") else {
        eprintln!("skip: no firmware library");
        return;
    };
    let boards = ["samsung-odyssey-g5", "dough-spectrum-one", "dell-s718ql"].map(|id| embedded(id).unwrap());
    let mut stack = vec![library];
    let mut seen = 0;
    while let Some(dir) = stack.pop() {
        for path in std::fs::read_dir(&dir).unwrap().flatten().map(|e| e.path()) {
            if path.is_dir() {
                stack.push(path);
                continue;
            }
            if path.extension().is_none_or(|x| x != "bin") {
                continue;
            }
            let image = emu_core::dump::read(&path).unwrap();
            for board in boards.iter().filter(|b| b.check_image(&image).is_ok()) {
                let Some(build) = board.build_of(&image).unwrap() else {
                    continue;
                };
                assert!(build.application.is_some(), "{} {}", board.id, build.id);
                // What a partition edit changes: the bytes the `checks` name.
                let mut copy = image.clone();
                for c in &build.checks {
                    copy[c.at as usize] ^= 0xff;
                }
                let again = board.build_of(&copy).unwrap().map(|b| b.id.as_str());
                assert_eq!(again, Some(build.id.as_str()), "{}", path.display());
                seen += 1;
            }
        }
    }
    assert!(seen == 0 || seen >= boards.len(), "only {seen} images were found");
}
