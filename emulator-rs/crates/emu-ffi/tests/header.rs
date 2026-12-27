//! The hand-written header is the contract: every exported function is declared in it, and the version matches.

#![allow(clippy::expect_used)]

use std::fs;
use std::path::Path;

fn exported_names() -> Vec<String> {
    let src = Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
    let mut names = Vec::new();
    for entry in fs::read_dir(src).expect("src dir") {
        let path = entry.expect("entry").path();
        if path.extension().is_none_or(|e| e != "rs") {
            continue;
        }
        let text = fs::read_to_string(&path).expect("source");
        for line in text.lines() {
            let rest =
                line.strip_prefix("pub unsafe extern \"C\" fn ").or_else(|| line.strip_prefix("pub extern \"C\" fn "));
            if let Some(name) = rest.and_then(|r| r.split('(').next()) {
                names.push(name.to_owned());
            }
        }
    }
    names.sort();
    names
}

#[test]
fn every_exported_function_is_declared_in_the_header() {
    let header = fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("include/emu_ffi.h")).expect("header");
    let names = exported_names();
    assert!(names.len() >= 32, "found only {names:?}");
    for name in &names {
        assert!(header.contains(&format!("{name}(")), "{name} is exported but not declared in emu_ffi.h");
    }
    for name in [
        "emu_write_mem",
        "emu_write_regs",
        "emu_set_pc",
        "emu_write_spr",
        "emu_call",
        "emu_add_hook",
        "emu_remove_hook",
    ] {
        assert!(names.iter().any(|n| n == name), "{name} missing from the library");
    }
}

#[test]
fn the_header_version_is_the_library_version() {
    let header = fs::read_to_string(Path::new(env!("CARGO_MANIFEST_DIR")).join("include/emu_ffi.h")).expect("header");
    let line = header.lines().find(|l| l.starts_with("#define EMU_ABI_VERSION")).expect("version define");
    assert_eq!(line, format!("#define EMU_ABI_VERSION {}u", emu_core::ABI_VERSION));
    let fields = header.lines().find(|l| l.starts_with("#define EMU_STATE_FIELDS_VERSION")).expect("fields version");
    assert_eq!(fields, "#define EMU_STATE_FIELDS_VERSION 1u");
}
