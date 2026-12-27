//! `emu run --cache` (`docs/snapshot_cache.md`) on a synthetic flash: the first run writes the cache, the second
//! restores it, both print what the run without the cache prints; `EMU_CACHE=off` and the options that cannot be cached
//! boot for real. The cache lives in the test's own scratch folder.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, have_registers, scratch, stderr_of, stdout, synthetic_flash};
use std::process::{Command, Output};

fn emu_cached(args: &[&str], cache_dir: &std::path::Path, off: bool) -> Output {
    let mut c = Command::new(env!("CARGO_BIN_EXE_emu"));
    // The synthetic flash is no monitor's image: name the board.
    c.args(args)
        .args(["--board", "dell-up2718q"])
        .env("EMU_CACHE_DIR", cache_dir)
        .env_remove("EMU_CACHE")
        .env_remove("EMU_EXEC_DIR");
    if off {
        c.env("EMU_CACHE", "off");
    }
    c.output().unwrap()
}

#[test]
fn run_with_cache_writes_then_restores_and_prints_the_same_record() {
    if !have_registers() {
        return;
    }
    let dir = scratch("cache_run");
    let flash = synthetic_flash(&dir);
    let flash = flash.to_str().unwrap();
    let cache = dir.join("cache");
    let plain = emu_cached(&["run", flash, "--steps", "50000", "--json"], &cache, false);
    assert_eq!(code(&plain), 0);
    assert!(!cache.exists(), "without --cache nothing is written");
    let args = ["run", flash, "--steps", "50000", "--json", "--cache"];
    let first = emu_cached(&args, &cache, false);
    assert_eq!(code(&first), 0, "{}", stderr_of(&first));
    assert!(stderr_of(&first).contains("booted and stored"), "{}", stderr_of(&first));
    let second = emu_cached(&args, &cache, false);
    assert!(stderr_of(&second).contains("restored from the cache"), "{}", stderr_of(&second));
    assert_eq!(stdout(&first), stdout(&plain));
    assert_eq!(stdout(&second), stdout(&plain), "a restored boot prints the record of a real one");
    assert!(std::fs::read_to_string(cache.join(".gitignore")).unwrap().contains('*'));
    let off = emu_cached(&args, &cache, true);
    assert!(stderr_of(&off).contains("booted (cache off"), "{}", stderr_of(&off));
    assert_eq!(stdout(&off), stdout(&plain));
}

#[test]
fn options_that_change_the_machine_boot_for_real() {
    if !have_registers() {
        return;
    }
    let dir = scratch("cache_opts");
    let flash = synthetic_flash(&dir);
    let flash = flash.to_str().unwrap();
    let cache = dir.join("cache");
    let out = emu_cached(&["run", flash, "--steps", "50000", "--cache", "--eeprom-blank"], &cache, false);
    assert_eq!(code(&out), 0, "{}", stderr_of(&out));
    assert!(!stderr_of(&out).contains("snapshot cache"), "{}", stderr_of(&out));
    assert!(!cache.exists());
}
