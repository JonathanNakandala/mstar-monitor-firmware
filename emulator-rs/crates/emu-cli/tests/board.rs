//! `emu board` and `--board`: listing, detection, the printed decision, explicit selection, refusal.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

mod common;
use common::{code, emu, have_registers, scratch, stdout, synthetic_flash};

fn stderr(o: &std::process::Output) -> String {
    String::from_utf8_lossy(&o.stderr).into_owned()
}

#[test]
fn list_names_both_profiles() {
    let o = emu(&["board", "list"]);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    assert!(text.contains("dell-up2718q") && text.contains("lg-27gl850") && text.contains("MST9U5"));
}

#[test]
fn validate_accepts_an_id_and_refuses_junk() {
    assert_eq!(code(&emu(&["board", "validate", "lg-27gl850"])), 0);
    let dir = scratch("board_validate");
    let bad = dir.join("bad.json");
    std::fs::write(&bad, "{\"schema\":\"emu.board/1\"}").unwrap();
    let o = emu(&["board", "validate", bad.to_str().unwrap()]);
    assert_eq!(code(&o), 2);
    assert!(stderr(&o).contains("missing"));
    assert_eq!(code(&emu(&["board", "validate", "/no/such/profile.json"])), 2);
}

#[test]
fn detect_says_no_profile_for_an_unknown_image() {
    let dir = scratch("board_detect");
    let flash = synthetic_flash(&dir);
    let o = emu(&["board", "detect", flash.to_str().unwrap()]);
    assert_eq!(code(&o), 1);
    let text = stdout(&o);
    assert!(text.contains("no board profile") && text.contains("update image"), "{text}");
}

#[test]
fn an_unknown_image_is_refused_and_the_message_says_what_was_found() {
    let dir = scratch("board_refused");
    let flash = synthetic_flash(&dir);
    let f = flash.to_str().unwrap();
    for args in [vec!["step", f, "10"], vec!["step", f, "10", "--require-board"], vec!["boot", f]] {
        let o = emu(&args);
        assert_eq!(code(&o), 2, "{args:?}: {}", stderr(&o));
        let text = stderr(&o);
        assert!(text.contains("no board profile matches"), "{text}");
        assert!(text.contains("16777216 bytes, no MStar partition table, no chip string"), "{text}");
        assert!(text.contains("mstarfw board new") && text.contains("generic-mstar"), "{text}");
    }
}

#[test]
fn the_generic_profile_is_opt_in_and_reports_how_far_it_got() {
    let dir = scratch("board_generic");
    // A table and nothing else: the generic profile needs one to know what to withhold.
    let mut image = vec![0u8; 0x0100_0000];
    image[0x32080..0x32088].copy_from_slice(b"TEL\x09X3i\x00");
    let path = dir.join("unknown.bin");
    std::fs::write(&path, &image).unwrap();
    let f = path.to_str().unwrap();
    assert_eq!(code(&emu(&["board", "detect", f])), 1, "detection never chooses it");
    assert_eq!(code(&emu(&["boot", f])), 2);
    let o = emu(&["boot", f, "--board", "generic-mstar"]);
    assert_eq!(code(&o), 0, "{}", stderr(&o));
    assert!(stderr(&o).contains("guesses only"), "{}", stderr(&o));
    let text = stdout(&o);
    assert!(
        text.contains("last milestone reached: stage1") && text.contains("stopped: stage2 was not reached"),
        "{text}"
    );
    // An update image is shorter than the chip: the generic profile pads it.
    image.truncate(0x001e_0000);
    std::fs::write(&path, &image).unwrap();
    let o = emu(&["boot", f, "--board", "generic-mstar"]);
    assert_eq!(code(&o), 0, "{}", stderr(&o));
}

#[test]
fn explicit_board_wins_and_says_whether_the_image_matches() {
    if !have_registers() {
        return;
    }
    let dir = scratch("board_explicit");
    let flash = synthetic_flash(&dir);
    let o = emu(&["step", flash.to_str().unwrap(), "10", "--board", "dell-up2718q"]);
    assert_eq!(code(&o), 0, "{}", stderr(&o));
    assert!(stderr(&o).contains("explicit --board; image does not match"), "{}", stderr(&o));
    let o = emu(&["step", flash.to_str().unwrap(), "10", "--board", "no-such-board"]);
    assert_eq!(code(&o), 2);
    assert!(stderr(&o).contains("unknown board"));
}

#[test]
fn the_dell_dump_is_detected_and_the_27gl850_dump_boots() {
    let root = emu_testkit::repo_file("firmware-library/UP2718Q-full-1.bin");
    if let Some(dell) = root.filter(|_| have_registers()) {
        let o = emu(&["board", "detect", dell.to_str().unwrap()]);
        assert_eq!(code(&o), 0);
        assert!(stdout(&o).starts_with("board dell-up2718q"));
    }
    let Some(lg) = emu_testkit::repo_file("firmware-library/lg-27gl850-first-2mb.bin") else { return };
    let o = emu(&["boot", lg.to_str().unwrap()]);
    assert_eq!(code(&o), 0, "{}", stderr(&o));
    assert!(stderr(&o).contains("board: lg-27gl850 (auto-detected"), "{}", stderr(&o));
    let text = stdout(&o);
    assert!(text.contains("stage2") && text.contains("prefix") && text.contains("0x002d0ca3"), "{text}");
}
