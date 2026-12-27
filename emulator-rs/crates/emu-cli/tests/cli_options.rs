//! The image options of the `emu` binary (`--patch`, `--eeprom`, `--eeprom-blank`) and `step --trace-insn`, on a
//! synthetic flash.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, emu_dell, have_registers, scratch, stdout, synthetic_flash};

macro_rules! setup {
    ($name:expr) => {{
        if !have_registers() {
            return;
        }
        let dir = scratch($name);
        let flash = synthetic_flash(&dir);
        (dir, flash.to_str().unwrap().to_owned())
    }};
}

#[test]
fn patch_changes_the_image_and_is_checked() {
    let (dir, flash) = setup!("patch");
    let plain = emu_dell(&["step", &flash, "10"]);
    assert_eq!(code(&plain), 0);
    assert!(stdout(&plain).contains("pc 0x000001c0"), "{}", stdout(&plain));
    let patch = dir.join("patch.json");
    std::fs::write(&patch, r#"[[256, "ffffffff"]]"#).unwrap();
    let patched = emu_dell(&["step", &flash, "10", "--patch", patch.to_str().unwrap()]);
    // The patched bytes change the length of the first instruction, so the block ends one byte further on.
    assert_eq!(code(&patched), 0, "{}", stdout(&patched));
    assert!(stdout(&patched).contains("pc 0x000001c1"), "{}", stdout(&patched));
    std::fs::write(&patch, r#"[[16777215, "aabb"]]"#).unwrap();
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--patch", patch.to_str().unwrap()])), 2, "outside the image");
    std::fs::write(&patch, "not json").unwrap();
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--patch", patch.to_str().unwrap()])), 2);
}

#[test]
fn eeprom_options() {
    let (dir, flash) = setup!("eeprom");
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--eeprom-blank"])), 0);
    let part = dir.join("part.bin");
    std::fs::write(&part, vec![0x5Au8; 0x20000]).unwrap();
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--eeprom", part.to_str().unwrap()])), 0);
    std::fs::write(&part, [0u8; 7]).unwrap();
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--eeprom", part.to_str().unwrap()])), 2, "wrong size");
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--eeprom", part.to_str().unwrap(), "--eeprom-blank"])), 2);
}

#[test]
fn trace_insn_lists_every_executed_instruction() {
    let (_d, flash) = setup!("trace_insn");
    let text = stdout(&emu_dell(&["step", &flash, "10", "--trace-insn"]));
    let insn_lines = text.lines().filter(|l| l.starts_with(' ') && l.contains("    bn.nop")).count();
    assert_eq!(insn_lines, 64, "{text}");
    assert!(text.lines().next().unwrap().contains("(+64)"), "{text}");
}

#[test]
fn interrupt_delivery_flag_is_accepted_and_checked() {
    let (_dir, flash) = setup!("delivery");
    for mode in ["nested", "vector"] {
        let out = emu_dell(&["step", &flash, "10", "--interrupt-delivery", mode]);
        assert_eq!(code(&out), 0, "{mode}: {}", stdout(&out));
        assert!(stdout(&out).contains("pc 0x000001c0"), "{}", stdout(&out));
    }
    // Global: also valid before the verb.
    assert_eq!(code(&emu_dell(&["--interrupt-delivery", "vector", "step", &flash, "10"])), 0);
    assert_eq!(code(&emu_dell(&["step", &flash, "10", "--interrupt-delivery", "sideways"])), 2);
    let help = stdout(&emu(&["run", "--help"]));
    assert!(
        help.contains("--interrupt-delivery <MODE>") && help.contains("nested") && help.contains("vector"),
        "{help}"
    );
}
