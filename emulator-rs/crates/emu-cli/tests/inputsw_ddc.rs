//! Stock UP2718Q `VCP 0x60` (input source). The stock firmware already answers Get and acts on Set, so these
//! scenarios pin what it does, including what a host must know before switching. Emulator only; ignored by default (needs
//! the stock dump).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_testkit::repo_file;
use std::process::Command;

fn check(name: &str) {
    let Some(image) = repo_file("firmware-library/UP2718Q-full-1.bin") else {
        eprintln!("skipped: no stock dump");
        return;
    };
    let root = image.parent().and_then(|p| p.parent()).unwrap();
    let file = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join(format!("tests/fixtures/inputsw/{name}.jsonl"));
    let out = Command::new(env!("CARGO_BIN_EXE_emu"))
        .current_dir(root)
        .arg("test")
        .arg(file)
        .args(["--scratch", root.join(".mstarfw/inputsw").join(name).to_str().unwrap()])
        .output()
        .unwrap();
    assert_eq!(out.status.code(), Some(0), "{}", String::from_utf8_lossy(&out.stdout));
}

macro_rules! scenarios {
    ($($name:ident),+) => {$(
        #[test]
        #[ignore = "boots the Dell stock dump; needs the local dump"]
        fn $name() {
            check(stringify!($name));
        }
    )+};
}

scenarios!(menu_and_ddc, values, empty_input, pbp, power_off);
