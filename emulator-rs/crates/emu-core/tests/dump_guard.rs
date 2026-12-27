//! Guard: firmware files are read through `emu_core::dump`, so that the Dell dump's Secure R2 and closed PM range are
//! never read by accident. A new `fs::read` or `File::open` of bytes anywhere in the workspace fails here; use
//! `emu_core::dump::read`. Add to a list below only with a reason.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use std::path::{Path, PathBuf};

/// Files that may open bytes directly: (path below `emulator-rs/`, why it cannot be the Dell dump).
const DIRECT: [(&str, &str); 15] = [
    ("crates/emu-core/src/dump.rs", "the reader itself"),
    ("crates/emu-core/tests/dump_guard.rs", "this file"),
    ("crates/emu-testkit/src/json.rs", "expected results in JSON"),
    ("crates/emu-window/src/library_match.rs", "reads only the identity ranges of the board profiles"),
    ("crates/hw-census/src/main.rs", "header bytes of a named input"),
    ("crates/emu-cli/src/commands/insn_run.rs", "instruction case file"),
    ("crates/emu-cli/src/commands/program.rs", "the first bytes, to tell an ELF program from an image"),
    ("crates/emu-cli/tests/program.rs", "the project's own test programs"),
    ("crates/emu-cli/tests/board_folder.rs", "built-in board data"),
    ("crates/calplan/src/main.rs", "calibration input"),
    ("crates/aeon-target/src/profile.rs", "target profile"),
    ("crates/emu-deflate/tests/roundtrip.rs", "compressed test inputs"),
    ("crates/fald-sim/tests/run.rs", "PNG"),
    ("crates/emu-fuzz/src/repro.rs", "fuzzer inputs"),
    ("crates/emu-machine/build.rs", "hashes source files at build time"),
];
/// Files that may call `read_whole` (every byte of the dump): they write or check a flashable image.
const WHOLE: [&str; 3] =
    ["crates/emu-core/src/dump.rs", "crates/boot-logo/src/main.rs", "crates/emu-core/tests/dump_guard.rs"];

fn sources(dir: &Path, out: &mut Vec<PathBuf>) {
    for entry in std::fs::read_dir(dir).unwrap().flatten() {
        let path = entry.path();
        if path.is_dir() {
            if path.file_name().is_some_and(|n| n != "target") {
                sources(&path, out);
            }
        } else if path.extension().is_some_and(|e| e == "rs") {
            out.push(path);
        }
    }
}

/// `fs::read(` not reached through `dump::`, or a `File::open`.
fn opens_bytes(line: &str) -> bool {
    let code = line.trim_start();
    !code.starts_with("//") && (code.contains("fs::read(") || code.contains("File::open("))
}

#[test]
fn firmware_is_read_through_the_holed_reader() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    let mut files = Vec::new();
    sources(&root.join("crates"), &mut files);
    sources(&root.join("emu-window-winit"), &mut files);
    assert!(files.len() > 100, "found {} sources", files.len());
    let mut bad = Vec::new();
    for file in files {
        let name = file.strip_prefix(&root).unwrap().to_string_lossy().replace('\\', "/");
        let text = std::fs::read_to_string(&file).unwrap();
        for (n, line) in text.lines().enumerate() {
            let direct = opens_bytes(line) && !DIRECT.iter().any(|(f, _)| *f == name);
            let whole = line.contains("dump::read_whole") && !WHOLE.contains(&name.as_str());
            if direct || whole {
                bad.push(format!("{name}:{}: {}", n + 1, line.trim()));
            }
        }
    }
    assert!(bad.is_empty(), "use emu_core::dump::read:\n{}", bad.join("\n"));
}

#[test]
fn only_the_dell_dump_is_holed() {
    let dir = Path::new(env!("CARGO_TARGET_TMPDIR")).join("dump_guard");
    std::fs::create_dir_all(&dir).unwrap();
    // A synthetic 16 MiB file of 0x11: no vendor bytes.
    for (name, holed) in [("UP2718Q-full-9.bin", true), ("other.bin", false)] {
        let path = dir.join(name);
        std::fs::write(&path, vec![0x11_u8; 0x100_0000]).unwrap();
        assert_eq!(emu_core::dump::is_dell_dump(&path), holed, "{name}");
        let got = emu_core::dump::read(&path).unwrap();
        // The first byte of each hole: the last bytes of the PM holes are the rebuilt stub head.
        for (from, _) in emu_core::dump::HOLES {
            assert_eq!(got[from], if holed { 0xFF } else { 0x11 }, "{name} {from:#x}");
        }
        assert_eq!(emu_core::dump::read_whole(&path).unwrap()[0x15_E478], 0x11);
    }
}
