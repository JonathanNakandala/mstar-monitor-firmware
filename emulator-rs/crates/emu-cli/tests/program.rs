//! `emu run program.elf`: stdout is the program's text and nothing else, the exit status is the program's code, 124 the
//! instruction limit and 125 an emulator error; the board comes from the note. No firmware is needed.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{code, emu, scratch, stdout};
use std::path::PathBuf;
use std::process::Output;

const LOAD: u32 = 0x20_1000;

fn code_of(name: &str) -> Vec<u8> {
    std::fs::read(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/bare").join(name)).unwrap()
}

/// A note with our name, `kind` and the zero-terminated `text`.
fn note(name: &[u8], kind: u32, text: &str) -> Vec<u8> {
    let desc = [text.as_bytes(), b"\0emulator only\0"].concat();
    let mut n = Vec::new();
    for v in [name.len() as u32, desc.len() as u32, kind] {
        n.extend(v.to_le_bytes());
    }
    for part in [name, &desc] {
        n.extend(part);
        n.resize(n.len().next_multiple_of(4), 0);
    }
    n
}

/// A little-endian ELF32 executable: `code` at [`LOAD`] and one `PT_NOTE` holding `notes`.
fn elf(code: &[u8], notes: &[u8]) -> Vec<u8> {
    let mut f = vec![0x7f, b'E', b'L', b'F', 1, 1, 1, 0];
    f.resize(16, 0);
    let half = |f: &mut Vec<u8>, v: u16| f.extend(v.to_le_bytes());
    let word = |f: &mut Vec<u8>, v: u32| f.extend(v.to_le_bytes());
    half(&mut f, 2);
    half(&mut f, 0x8466);
    for v in [1, LOAD, 52, 0, 2] {
        word(&mut f, v);
    }
    for v in [52, 32, 2, 40, 0, 0] {
        half(&mut f, v);
    }
    let (at, len) = (52 + 64, code.len() as u32);
    for v in [1, at, LOAD, LOAD, len, len, 5, 1, 4, at + len, 0, 0, notes.len() as u32, notes.len() as u32, 4, 4] {
        word(&mut f, v);
    }
    f.extend(code);
    f.extend(notes);
    f
}

/// Runs `bytes` as a file with `emu run` and the further arguments.
fn run(test: &str, bytes: &[u8], args: &[&str]) -> Output {
    let path = scratch(&format!("program_{test}")).join("program.elf");
    std::fs::write(&path, bytes).unwrap();
    let mut all = vec!["run", path.to_str().unwrap()];
    all.extend(args);
    emu(&all)
}

fn stderr(o: &Output) -> String {
    String::from_utf8_lossy(&o.stderr).into_owned()
}

fn generic(fixture: &str) -> Vec<u8> {
    elf(&code_of(fixture), &note(b"AEON\0", 1, "aeon-r2-generic"))
}

#[test]
fn stdout_is_exactly_the_text_of_the_program() {
    let o = run("hello", &generic("hello.bin"), &[]);
    assert_eq!((code(&o), stdout(&o).as_str()), (0, "Hello, world\n"));
    assert_eq!(stderr(&o), "emu: board aeon-r2-generic (exists only in the emulator, not a monitor)\n");
}

#[test]
fn the_exit_status_is_the_code_of_the_program() {
    let o = run("exit3", &generic("exit3.bin"), &[]);
    assert_eq!((code(&o), stdout(&o).as_str()), (3, ""));
}

#[test]
fn the_instruction_limit_is_status_124() {
    let o = run("limit", &generic("spin.bin"), &["--limit", "2500000"]);
    assert_eq!((code(&o), stdout(&o).as_str()), (124, ""));
    assert!(stderr(&o).contains("stopped after 2500000 instructions (--limit) at pc 0x00201000"), "{}", stderr(&o));
}

#[test]
fn a_fault_is_status_125_and_names_the_address() {
    let o = run("fault", &generic("fault.bin"), &[]);
    assert_eq!(code(&o), 125);
    assert!(stderr(&o).contains("the program failed at pc 0x00201006"), "{}", stderr(&o));
}

#[test]
fn stats_go_to_stderr() {
    let o = run("stats", &generic("hello.bin"), &["--stats"]);
    assert_eq!((code(&o), stdout(&o).as_str()), (0, "Hello, world\n"));
    assert!(
        stderr(&o).contains("emu: 31 instructions, pc ") && stderr(&o).contains("r1  0x00800000"),
        "{}",
        stderr(&o)
    );
}

#[test]
fn the_note_chooses_the_board_and_another_board_is_refused() {
    let hello = generic("hello.bin");
    assert_eq!(code(&run("same", &hello, &["--board", "aeon-r2-generic"])), 0);
    let o = run("other", &hello, &["--board", "bare-aeon"]);
    assert_eq!((code(&o), stdout(&o).as_str()), (125, ""));
    assert!(stderr(&o).contains("built for board aeon-r2-generic, not bare-aeon"), "{}", stderr(&o));
    // a note of someone else before ours is passed over
    let both = [note(b"GNU\0", 1, "x"), note(b"AEON\0", 1, "aeon-r2-generic")].concat();
    assert_eq!(code(&run("both", &elf(&code_of("hello.bin"), &both), &[])), 0);
}

#[test]
fn a_program_without_our_note_needs_a_board() {
    for (name, notes) in [("none", vec![]), ("cut", note(b"AEON\0", 1, "aeon-r2-generic")[..20].to_vec())] {
        let plain = elf(&code_of("hello.bin"), &notes);
        let o = run(name, &plain, &[]);
        assert_eq!(code(&o), 125, "{name}");
        assert!(stderr(&o).contains("name it with --board"), "{}", stderr(&o));
        assert_eq!(code(&run(name, &plain, &["--board", "bare-aeon"])), 0, "{name}");
    }
}

#[test]
fn a_monitor_board_is_refused() {
    let o = run("monitor", &elf(&code_of("hello.bin"), &note(b"AEON\0", 1, "dell-up2718q")), &[]);
    assert_eq!(code(&o), 125);
    assert!(stderr(&o).contains("not a bare-program board"), "{}", stderr(&o));
}

#[test]
fn options_of_the_other_kind_of_file_are_refused() {
    let o = run("steps", &generic("hello.bin"), &["--steps", "5"]);
    assert_eq!((code(&o), stdout(&o).as_str()), (125, ""));
    assert!(stderr(&o).contains("--steps is for firmware images"), "{}", stderr(&o));
    let o = run("firmware", &[0xff; 64], &["--stats", "--steps", "5"]);
    assert_eq!(code(&o), 2);
    assert!(stderr(&o).contains("--stats is for ELF programs"), "{}", stderr(&o));
}
