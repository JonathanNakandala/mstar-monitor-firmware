//! The binaries as a user runs them (no device; a stand-in for the emulator).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use std::io::Write;
use std::process::{Command, Stdio};

const VALIDATE: &str = env!("CARGO_BIN_EXE_ddc-validate");
const CONFORM: &str = env!("CARGO_BIN_EXE_ddc-conform");
const PROBE: &str = env!("CARGO_BIN_EXE_ddc-probe");

/// Exit code, standard output, standard error.
fn start(program: &str, args: &[&str]) -> (i32, String, String) {
    let out = Command::new(program).args(args).output().unwrap();
    let text = |b: &[u8]| String::from_utf8_lossy(b).into_owned();
    (out.status.code().unwrap(), text(&out.stdout), text(&out.stderr))
}

fn run(args: &[&str]) -> (i32, String) {
    let (code, out, _) = start(VALIDATE, args);
    (code, out)
}

fn sample(name: &str) -> String {
    format!("{}/tests/{name}", env!("CARGO_MANIFEST_DIR"))
}

fn json(args: &[&str]) -> serde_json::Value {
    serde_json::from_str(&run(args).1).unwrap()
}

#[test]
fn good_trace_exits_zero() {
    let (code, out) = run(&["trace", &sample("traces/good.txt")]);
    assert_eq!((code, out.contains("0 findings")), (0, true), "{out}");
}

#[test]
fn bad_trace_finds_each_rule() {
    let (code, out) = run(&["trace", &sample("traces/bad.txt")]);
    assert_eq!(code, 1);
    for rule in ["checksum", "null-reply", "timing-early-read", "timing-gap", "missing-reply", "vcp-access"] {
        assert!(out.contains(rule), "{rule} missing in {out}");
    }
}

#[test]
fn frames_caps_and_usage() {
    assert_eq!(run(&["frame", "6E 51 82 01 10 AC"]).0, 0);
    assert_eq!(run(&["frame", "6E 51 82 01 10 AD"]).0, 1);
    assert_eq!(run(&["frame", "--reply", "6E 80 BE"]).0, 0);
    assert_eq!(run(&["frame", "--reply", "6F 6E 80 BE"]).0, 0);
    assert_eq!(run(&["caps", "(prot(monitor)type(lcd)cmds(01 02 03 07 0C E3 F3)vcp(10 12))"]).0, 0);
    assert_eq!(run(&["caps", "(prot(monitor)"]).0, 1);
    assert_eq!(run(&["bogus"]).0, 2);
    assert_eq!(run(&[]).0, 2);
}

#[test]
fn a_misspelt_option_or_command_is_refused() {
    let (code, out, err) = start(VALIDATE, &["frame", "--famly", "dell", "6E 51 82 01 10 AC"]);
    assert_eq!((code, out.as_str()), (2, ""));
    assert!(err.contains("did you mean --family?"), "{err}");
    assert!(start(VALIDATE, &["frmae", "6E"]).2.contains("did you mean frame?"));
    // An option of another command is no option here.
    assert_eq!(run(&["caps", "--reply", "()"]).0, 2);
    for (program, args) in [(CONFORM, &["x.bin", "--limt", "1"][..]), (PROBE, &["x.bin", "caps", "--limt", "1"])] {
        let (code, _, err) = start(program, args);
        assert_eq!(code, 2);
        assert!(err.contains("did you mean --limit?"), "{err}");
    }
    assert!(start(PROBE, &["x.bin", "raw", "--code", "1G"]).2.contains("--code: not a hex byte"));
    assert!(start(PROBE, &["x.bin", "cpas"]).2.contains("unknown probe"));
}

#[test]
fn help_is_not_an_error_and_explains_every_option() {
    for args in [&["--help"][..], &["-h"], &["help"], &["frame", "--help"]] {
        let (code, out, err) = start(VALIDATE, args);
        assert_eq!((code, err.as_str()), (0, ""), "{args:?}");
        for word in ["ddcutil", "--fuzz", "--board", "--json", "NEVER SEND", "Exit code", "ktc-m27p20p"] {
            assert!(out.contains(word), "{word} missing");
        }
    }
    for (program, words) in [
        (CONFORM, &["--map", "--port-var", "--poke", "--watch", "--peek", "--no-pm-peer", "--limit", "--board"][..]),
        (PROBE, &["sweep", "stale", "--code", "--map", "--limit"]),
    ] {
        let (code, out, _) = start(program, &["--help"]);
        assert_eq!(code, 0);
        assert!(words.iter().all(|w| out.contains(w)), "{out}");
    }
}

#[test]
fn the_corpus_carries_its_warning() {
    let (code, out) = run(&["corpus", "frames", "--count", "5"]);
    let (warning, messages): (Vec<&str>, Vec<&str>) = out.lines().partition(|l| l.starts_with('#'));
    assert_eq!((code, messages.len()), (0, 5));
    assert!(warning[0].contains("NEVER SEND THESE TO A MONITOR"), "{out}");
}

#[test]
fn the_summary_comes_first_and_names_the_rules() {
    let (_, out) = run(&["frame", "6E 51 82 01 10 AD"]);
    assert!(out.starts_with("SUMMARY\n") && out.contains("no monitor was named"), "{out}");
    let at = |s: &str| out.find(s).unwrap_or_else(|| panic!("{s} missing in {out}"));
    assert!(at("The checksum is wrong [important]") < at("DETAILS") && at("DETAILS") < at("expected 0xAC"));
    let (_, out) = run(&["frame", "--board", "acme-x1", "6E 51 82 01 10 AC"]);
    assert!(out.contains("general rules only: nothing is recorded for \"acme-x1\""), "{out}");
}

#[test]
fn a_makers_message_depends_on_the_board() {
    let message = "6E 51 82 CC F7 86";
    assert_eq!(run(&["frame", message]).0, 0);
    assert!(run(&["frame", message]).1.contains("a message of the maker, unknown here"));
    let (code, out) = run(&["frame", "--board", "ktc-m27p20p", message]);
    assert_eq!((code, out.contains("writing the flash")), (1, true), "{out}");
    assert_eq!(run(&["frame", "--board", "ktc-m27p20p", "--family", "dell", message]).0, 2);
}

#[test]
fn json_holds_every_finding() {
    let j = json(&["trace", "--json", &sample("traces/bad.txt")]);
    assert_eq!((j["exit_code"].as_u64(), j["findings"].as_array().unwrap().len()), (Some(1), 8));
    assert!(j["problems"].as_array().unwrap().len() < 8);
    let j = json(&["frame", "--json", "6E 51 82 01 10 AC"]);
    assert_eq!(j["findings"], serde_json::json!([]));
    let j = json(&["ddcutil", "--json", &sample("ddcutil/getvcp.txt")]);
    assert_eq!(
        (j["values"].as_array().unwrap().len(), j["list"]["codes"][3]["values"][1]["code"].as_str()),
        (7, Some("11"))
    );
}

#[test]
fn saved_ddcutil_output_is_read_and_serial_numbers_are_not_shown() {
    assert_eq!(run(&["ddcutil", &sample("ddcutil/capabilities_verbose.txt")]).0, 0);
    assert_eq!(run(&["ddcutil", &sample("ddcutil/capabilities_bad.txt")]).0, 1);
    let path = sample("ddcutil/getvcp.txt");
    for args in [&["ddcutil", &path][..], &["ddcutil", "--json", &path]] {
        let (code, out) = run(args);
        assert_eq!(code, 1);
        assert!(out.contains("120") && !out.contains("INVENTED123"), "{out}");
    }
    let (code, _, err) = start(VALIDATE, &["caps", "--file", &path]);
    assert_eq!((code, err.contains("ddc-validate ddcutil FILE")), (2, true), "{err}");
}

#[test]
fn a_file_can_come_from_standard_input() {
    let mut child =
        Command::new(VALIDATE).args(["ddcutil", "-"]).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().unwrap();
    child.stdin.take().unwrap().write_all(b"VCP 10 C 50 100\r\n").unwrap();
    assert_eq!(child.wait_with_output().unwrap().status.code(), Some(0));
}

#[test]
fn an_empty_recording_is_not_a_clean_one() {
    assert_eq!(run(&["trace", "/dev/null"]).0, 2);
}

/// A stand-in for `emu`: prints one answer with a maker's reply opcode, which is only a note.
#[cfg(unix)]
#[test]
fn notes_alone_are_no_fault_for_emu() {
    use std::os::unix::fs::PermissionsExt;
    let dir = std::env::temp_dir().join(format!("ddc-validate-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let (program, image) = (dir.join("emu"), dir.join("image.bin"));
    let data = [0x99u8, 1];
    let reply = ddc_validate::report::hex(&ddc_validate::frame::build_reply(&data)[1..]);
    let line = format!("ddc:0 sent 99 ended replied reply {reply} hung_at - pc 0x1");
    std::fs::write(&program, format!("#!/bin/sh\necho '{line}'\n")).unwrap();
    std::fs::set_permissions(&program, std::fs::Permissions::from_mode(0o755)).unwrap();
    std::fs::write(&image, [0u8; 16]).unwrap();
    let args = ["emu", "--emu", program.to_str().unwrap(), "--image", image.to_str().unwrap(), "--msg", "99"];
    let (code, out, err) = start(VALIDATE, &args);
    std::fs::remove_dir_all(&dir).unwrap();
    assert_eq!(code, 0, "{out}{err}");
    assert!(out.contains("no fault found; 1 to note") && out.contains("info vendor"), "{out}");
}
