//! The synthetic board of the default tier and the transcript runner. No firmware: a 17-byte AEON program at the reset
//! address counts passes into the word at SRAM base (the board's tick word, so one pass of its loop is one virtual tick); the
//! board profile extends the Dell one with that main loop and two key events. The program came from `aeon-mc` (`bg.movhi
//! r4,0xb000; bg.lwz r3,0(r4); bn.addi r3,r3,1; bg.sw 0(r4),r3; bt.j _start`).
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_session::Server;
use std::path::{Path, PathBuf};

const PROGRAM: [u8; 17] =
    [0xc0, 0x96, 0x00, 0x01, 0xec, 0x64, 0x00, 0x02, 0x1c, 0x63, 0x01, 0xec, 0x64, 0x00, 0x00, 0x93, 0xf1];

/// The same loop with a second exit: once the word at SRAM base + 4 is 1 (the `poke` event writes it) it reads an
/// address in register space that no table lists, which stops the machine (`UnknownRegister`).
const FAULT: [u8; 35] = [
    0xc0, 0x96, 0x00, 0x01, 0xec, 0x64, 0x00, 0x02, 0x1c, 0x63, 0x01, 0xec, 0x64, 0x00, 0x00, 0xec, 0xa4, 0x00, 0x06,
    0xd0, 0xa1, 0x00, 0x32, 0x93, 0xe9, 0xc0, 0xd4, 0x00, 0x01, 0xec, 0xe6, 0x00, 0x02, 0x93, 0xf8,
];

const BOARD: &str = r#"{"schema":"emu.board/1","extends":"dell-up2718q","id":"serve-fake","name":"emu serve test board","family":"fake","soc":"MST9U4","monitor":"none",
"hooks":{"status":"proposed","delay_busy":null,"delay_ms":null,"assert":null,"flash_read":null,"main_loop":"0x100","standby":null,"pm_read":null,"pm_key_xdata":null,"module_load":null},
"interrupt":{"status":"proposed","handler":null,"tick_word":"0xb0000000"},
"events":{"status":"proposed","events":{
 "key_press_menu":{"what":"menu key","effects":[{"kind":"key","op":"or","value":"0x10","reads":"test program: nothing reads it"}]},
 "key_release_all":{"what":"release","effects":[{"kind":"key","op":"set","value":"0","reads":"test program: nothing reads it"}]},
 "poke":{"what":"store 1 at SRAM base + 4","effects":[{"kind":"write","address":"0xb0000004","value":"1","width":4,"mode":"once","reads":"the fault program reads it"}]}}},
"notes":"synthetic"}"#;

/// A scratch folder per test, removed when the guard drops.
pub struct Dir(pub PathBuf);

impl Dir {
    pub fn new(name: &str) -> Self {
        let p = std::env::temp_dir().join(format!("emu_session_{name}_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).unwrap();
        Self(p)
    }
}

impl Drop for Dir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// Writes the flash image and the board profile into `dir`; their paths.
pub fn fixtures(dir: &Path) -> (PathBuf, PathBuf) {
    image(dir, "fake.bin", &PROGRAM)
}

/// As [`fixtures`] with the program that stops after the `poke` event.
pub fn fault_fixtures(dir: &Path) -> (PathBuf, PathBuf) {
    image(dir, "fault.bin", &FAULT)
}

fn image(dir: &Path, name: &str, program: &[u8]) -> (PathBuf, PathBuf) {
    let mut flash = vec![0u8; 0x0100_0000];
    flash[0x100..0x100 + program.len()].copy_from_slice(program);
    let (f, b) = (dir.join(name), dir.join("fake_board.json"));
    std::fs::write(&f, flash).unwrap();
    std::fs::write(&b, BOARD).unwrap();
    (f, b)
}

/// Runs the request lines of `input` (with `{FLASH}` and `{BOARD}` replaced) through a server whose scratch folder is
/// `scratch`; the response lines. Stops after a `shutdown` that succeeded, as the server does.
pub fn transcript(input: &str, scratch: &Path, subs: &[(&str, &str)]) -> Vec<String> {
    transcript_with(input, scratch, None, subs)
}

/// As [`transcript`] with the boot cache directory the server was started with.
pub fn transcript_with(input: &str, scratch: &Path, cache: Option<PathBuf>, subs: &[(&str, &str)]) -> Vec<String> {
    let mut server = Server::new(scratch, cache).unwrap();
    let mut out = Vec::new();
    for line in input.lines().filter(|l| !l.trim().is_empty()) {
        let mut line = line.to_owned();
        for (from, to) in subs {
            line = line.replace(from, &to.replace('\\', "\\\\"));
        }
        let (text, go) = server.handle(&line);
        out.push(text);
        if !go {
            break;
        }
    }
    out
}

/// The system's own words for an error depend on its kind and language, so only `(os error N)` is compared.
pub fn without_os_wording(line: &str) -> String {
    let Some((head, tail)) = line.split_once(" (os error ") else { return line.to_owned() };
    let head = head.rsplit_once(": ").map_or(head, |(before, _)| before);
    format!("{head} (os error {tail}")
}

/// Compares with the golden file (`UPDATE_GOLDEN=1` rewrites it).
pub fn check_golden(name: &str, got: &[String]) {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/golden").join(name);
    let text = got.join("\n") + "\n";
    if std::env::var_os("UPDATE_GOLDEN").is_some() {
        std::fs::write(&path, &text).unwrap();
        return;
    }
    let want = std::fs::read_to_string(&path)
        .unwrap_or_else(|e| panic!("{}: {e} (UPDATE_GOLDEN=1 writes it)", path.display()));
    for (i, (w, g)) in want.lines().zip(text.lines()).enumerate() {
        assert_eq!(without_os_wording(w), without_os_wording(g), "{name} line {} differs", i + 1);
    }
    assert_eq!(want.lines().count(), text.lines().count(), "{name}: different number of lines");
}
