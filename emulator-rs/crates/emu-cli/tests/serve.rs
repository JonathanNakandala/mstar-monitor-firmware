//! `emu serve` as a process: the same transcript as `emu-session/tests/fake.rs` goes in on stdin and the golden lines come
//! out on stdout, nothing else. No firmware: the synthetic board of the session crate's tests.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
#[path = "../../emu-session/tests/common/mod.rs"]
mod fake;

use std::io::Write;
use std::process::{Command, Stdio};

fn serve(args: &[&str], input: &str) -> std::process::Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_emu"))
        .arg("serve")
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(input.as_bytes()).unwrap();
    child.wait_with_output().unwrap()
}

#[test]
fn the_process_gives_the_golden_transcript_on_stdout() {
    let dir = fake::Dir::new("cli_serve");
    let (flash, board) = fake::fixtures(&dir.0);
    let input = include_str!("../../emu-session/tests/golden/fake.in.jsonl")
        // the paths go into JSON strings: a Windows `\` is escaped, as in the session crate's `transcript`
        .replace("{FLASH}", &flash.to_str().unwrap().replace('\\', "\\\\"))
        .replace("{BOARD}", &board.to_str().unwrap().replace('\\', "\\\\"));
    let scratch = dir.0.join("scratch");
    let out = serve(&["--scratch", scratch.to_str().unwrap()], &input);
    assert_eq!(out.status.code(), Some(0), "{}", common::stderr_of(&out));
    let want = include_str!("../../emu-session/tests/golden/fake.out.jsonl");
    let lines = |text: &str| text.split('\n').map(fake::without_os_wording).collect::<Vec<_>>();
    assert_eq!(lines(&common::stdout(&out)), lines(want), "stdout is the response lines and nothing else");
    assert!(scratch.join("states/b.emstate").is_file(), "a state file was written below the scratch folder");
    assert!(!dir.0.join("escape.emstate").exists());
}

#[test]
fn the_end_of_input_ends_the_server_and_a_bad_line_does_not() {
    let dir = fake::Dir::new("cli_serve_eof");
    let out = serve(&["--scratch", dir.0.join("s").to_str().unwrap()], "{oops\n\n{\"op\":\"info\"}\n");
    assert_eq!(out.status.code(), Some(0));
    let text = common::stdout(&out);
    let lines: Vec<&str> = text.lines().collect();
    assert_eq!(lines.len(), 2, "{text}");
    assert!(lines[0].contains("\"ok\":false") && lines[1].contains("\"ok\":true"));
}

#[test]
fn a_scratch_folder_is_required() {
    let out = Command::new(env!("CARGO_BIN_EXE_emu")).arg("serve").output().unwrap();
    assert_eq!(common::code(&out), 2);
}
