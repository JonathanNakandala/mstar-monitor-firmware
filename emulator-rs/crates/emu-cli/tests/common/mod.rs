//! Helpers shared by the CLI tests: run the `emu` binary, build a synthetic flash.
#![allow(dead_code, unreachable_pub)]

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

/// 16 MiB of zero bytes: `bn.nop` from the reset address on, so the core only ever runs nops (stage 1, nothing hooked).
pub fn synthetic_flash(dir: &Path) -> PathBuf {
    let path = dir.join("synthetic.bin");
    std::fs::write(&path, vec![0u8; 0x0100_0000]).unwrap();
    path
}

/// Removes the scratch folders a test created when its thread ends (pass or fail), so TMPDIR does not fill up.
struct Cleanup(std::cell::RefCell<Vec<PathBuf>>);

impl Drop for Cleanup {
    fn drop(&mut self) {
        for dir in self.0.borrow().iter() {
            let _ = std::fs::remove_dir_all(dir);
        }
    }
}

thread_local! {
    static CLEANUP: Cleanup = const { Cleanup(std::cell::RefCell::new(Vec::new())) };
}

/// A fresh scratch folder for one test, removed when the test's thread ends (drop guard in a thread-local; the path
/// stays valid for the whole test, also when only a temporary value was passed on).
pub fn scratch(name: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!("emu_cli_{name}_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    CLEANUP.with(|c| c.0.borrow_mut().push(dir.clone()));
    dir
}

/// Runs `emu` with the arguments; the output as the OS gave it.
pub fn emu(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_emu")).args(args).output().unwrap()
}

/// `emu` with the Dell model named: the synthetic flash is no monitor's image, and an unknown image is refused.
pub fn emu_dell(args: &[&str]) -> Output {
    emu(&[args, &["--board", "dell-up2718q"]].concat())
}

/// Standard output as text.
pub fn stdout(o: &Output) -> String {
    String::from_utf8_lossy(&o.stdout).into_owned()
}

/// Standard error as text.
pub fn stderr_of(o: &Output) -> String {
    String::from_utf8_lossy(&o.stderr).into_owned()
}

/// The exit code.
pub fn code(o: &Output) -> i32 {
    o.status.code().unwrap_or(-1)
}

/// False (and a printed note) when `registers.json` cannot be found, so the machine cannot be built.
pub fn have_registers() -> bool {
    let ok = emu_machine::registers_path().is_some();
    if !ok {
        eprintln!("SKIP: registers.json not found");
    }
    ok
}
