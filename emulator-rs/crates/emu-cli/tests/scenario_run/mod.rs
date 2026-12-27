//! One `emu test` process per scenario file, so that the files run side by side under nextest. The three lists below
//! together name every file of `data/scenarios/` (checked by `scenarios.rs`).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]
#![allow(dead_code, reason = "each test binary uses its own part")]

use emu_testkit::repo_file;
use serde_json::Value;
use std::path::PathBuf;
use std::process::Command;

pub(crate) fn dir() -> PathBuf {
    std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/scenarios")
}

/// Runs `file` (a stem in [`dir`]) through `emu test` on the stock dump, with a scratch folder of its own below
/// `.mstarfw/<folder>/`. `None` (with a message) when the dump or another
/// firmware file the scenario needs is absent, else the process status and the report.
pub(crate) fn run(folder: &str, file: &str) -> Option<(Option<i32>, Value)> {
    let Some(image) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return None;
    };
    let root = image.parent().and_then(|p| p.parent()).unwrap().to_path_buf();
    let scratch = root.join(".mstarfw").join(folder).join(file);
    std::fs::create_dir_all(&scratch).unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_emu"))
        .current_dir(&root)
        .arg("test")
        .arg(dir().join(format!("{file}.jsonl")))
        .args(["--scratch", scratch.to_str().unwrap(), "--cache-dir", root.join(".emu-cache").to_str().unwrap()])
        .output()
        .unwrap();
    let report: Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(report["scenarios"].as_array().unwrap().len(), 1, "{file}");
    let s = &report["scenarios"][0];
    if s["status"] == "skipped" && s["error"].as_str().is_some_and(|e| e.ends_with("which is not there")) {
        eprintln!("skipped: {}", s["error"]);
        return None;
    }
    Some((out.status.code(), report))
}
