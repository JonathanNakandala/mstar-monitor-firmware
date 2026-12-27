//! `emu discover`: the summary comes first, its "Next" command can be pasted, and files it cannot run are explained.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

mod common;
use common::{code, scratch, stderr_of, stdout};
use std::path::Path;
use std::process::{Command, Output};

/// Our own words: wait at 0x108 until bit 7 of the register is set, then stay at 0x118.
fn waiting(dir: &Path, name: &str, register: u32) {
    let mut image = vec![0u8; 0x0100_0000];
    let words = [
        0xC060_0001 | (register >> 16) << 5, // movhi r3
        0xC863_0000 | (register & 0xffff),   // ori r3
        0xF083_0000,                         // lbz r4,0(r3)
        0xC484_0080,                         // andi r4,r4,0x80
        0xC080_0000,                         // sfeqi r4,0
        0xD400_0003 | (0x7f_fff4 << 3),      // bf back to the read
        0xE400_0001,                         // j to itself
    ];
    for (i, w) in words.iter().enumerate() {
        image[0x100 + 4 * i..0x104 + 4 * i].copy_from_slice(&u32::to_be_bytes(*w));
    }
    std::fs::write(dir.join(name), image).unwrap();
}

fn run_in(dir: &Path, args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_emu")).current_dir(dir).args(args).output().unwrap()
}

/// The command under "Next:".
fn next(text: &str) -> Option<String> {
    text.lines().skip_while(|l| !l.starts_with("Next:")).nth(1)?.strip_prefix("  ").map(str::to_owned)
}

const BOARD: [&str; 5] = ["--board", "dell-up2718q", "--no-table", "--steps", "300000"];

#[test]
fn the_next_command_can_be_pasted_and_leads_past_the_wait() {
    let dir = scratch("discover_next");
    waiting(&dir, "it's (1).bin", 0xa0f0_0100);
    let o = run_in(&dir, &[&["discover", "it's (1).bin"], &BOARD[..]].concat());
    let text = stdout(&o);
    assert_eq!(code(&o), 0, "{}", stderr_of(&o));
    assert!(text.starts_with("Careful:") && text.contains("\nHow far: the start-up code only"), "{text}");
    assert!(!text.contains("P0001"), "the details wait for --verbose: {text}");
    let command = next(&text).expect("a command");
    let again = Command::new("sh").current_dir(&dir).args(["-c", &command]).output().unwrap();
    let after = stdout(&again);
    assert_eq!(code(&again), 0, "{command}: {}", stderr_of(&again));
    assert!(dir.join("overlay.json").is_file(), "{command}");
    assert!(text.contains("waits for register 0xa0f00100") && !after.contains("waits for register"), "{after}");
}

#[test]
fn verbose_keeps_the_details_and_the_file_has_the_summary() {
    let dir = scratch("discover_out");
    waiting(&dir, "a.bin", 0xa0f0_0100);
    let o = run_in(&dir, &[&["discover", "a.bin", "--verbose", "--out", "a.json"], &BOARD[..]].concat());
    let text = stdout(&o);
    let (summary, details) = (text.find("How far:").unwrap(), text.find("discover dell-up2718q:").unwrap());
    assert!(summary < details && text.contains("P0001") && text.contains("next unknown:"), "{text}");
    let doc: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(dir.join("a.json")).unwrap()).unwrap();
    for old in ["schema", "board", "run", "unknown_reads", "proposals", "hook_candidates", "borrowed_from"] {
        assert!(!doc[old].is_null(), "{old}");
    }
    assert_eq!(doc["summary"]["stop"]["kind"], "waiting");
    assert_eq!(doc["summary"]["next_command"].as_str(), next(&text).as_deref());
}

#[test]
fn a_closed_register_ends_the_rounds() {
    let dir = scratch("discover_closed");
    waiting(&dir, "a.bin", 0xa020_6600);
    let rounds = ["--overlay", "o.json", "--apply", "all", "--rounds", "8"];
    let o = run_in(&dir, &[&["discover", "a.bin"], &BOARD[..], &rounds[..]].concat());
    let text = stdout(&o);
    assert!(text.contains("The run ends here on purpose.") && text.contains("Next: nothing."), "{text}");
    assert_eq!(next(&text).as_deref(), None, "{text}");
    assert!(!dir.join("o.json").exists(), "nothing was taken over");
}

#[test]
fn a_file_for_another_chip_and_a_monitor_nobody_added_get_different_advice() {
    let dir = scratch("discover_refuse");
    std::fs::write(dir.join("other.bin"), vec![0u8; 0x2_0000]).unwrap();
    let mut table = vec![0u8; 0x0100_0000];
    table[0x32080..0x32088].copy_from_slice(b"TEL\x09X3i\x00");
    std::fs::write(dir.join("new.bin"), table).unwrap();
    for (args, says, command) in [
        (&["discover", "other.bin"][..], "nothing in it says that it is for an MStar", "mstarfw triage other.bin"),
        (&["discover", "other.bin", "--board", "generic-mstar"], "nothing in it says", "mstarfw triage other.bin"),
        (&["discover", "new.bin"], "a monitor nobody has added yet", "mstarfw board new new.bin --into my-board"),
    ] {
        let o = run_in(&dir, args);
        let text = stderr_of(&o);
        assert_eq!((code(&o), stdout(&o).as_str()), (2, ""), "{args:?}: {text}");
        assert!(text.contains("How far: nowhere. The file was not run.") && text.contains(says), "{args:?}: {text}");
        assert_eq!(next(&text).as_deref(), Some(command), "{args:?}: {text}");
    }
}
