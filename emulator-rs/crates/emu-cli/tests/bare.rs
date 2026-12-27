//! `emu bare`: the hello world, a loop with a call, faults, the budget, arguments, exit status, ELF loading, the JSON
//! schema `emu.bare/1`. The programs are our own, assembled by `fixtures/bare/assemble.py`. No firmware is needed.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{code, emu, scratch, stdout};
use serde_json::Value;
use std::path::PathBuf;

fn fixture(name: &str) -> String {
    let p = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("tests/fixtures/bare").join(name);
    p.to_str().unwrap().to_owned()
}

fn bare_json(args: &[&str]) -> (Value, i32) {
    let mut a = vec!["bare", "--json"];
    a.extend_from_slice(args);
    let o = emu(&a);
    (serde_json::from_str(&stdout(&o)).unwrap_or_else(|e| panic!("{e}: {}", stdout(&o))), code(&o))
}

/// An ELF32 executable with one `PT_LOAD` (`vaddr`, the bytes, `extra` zero bytes of bss) in either byte order.
fn elf(little: bool, machine: u16, vaddr: u32, data: &[u8], extra: u32) -> Vec<u8> {
    let h16 = |v: u16| if little { v.to_le_bytes() } else { v.to_be_bytes() };
    let h32 = |v: u32| if little { v.to_le_bytes() } else { v.to_be_bytes() };
    let mut f = vec![0x7f, b'E', b'L', b'F', 1, if little { 1 } else { 2 }, 1, 0];
    f.resize(16, 0);
    f.extend(h16(2)); // ET_EXEC
    f.extend(h16(machine));
    f.extend(h32(1));
    f.extend(h32(vaddr)); // entry
    f.extend(h32(52)); // phoff
    f.extend(h32(0)); // shoff
    f.extend(h32(0)); // flags
    f.extend(h16(52));
    f.extend(h16(32));
    f.extend(h16(1)); // phnum
    f.extend(h16(40));
    f.extend(h16(0));
    f.extend(h16(0));
    for v in [1, 84, vaddr, vaddr, data.len() as u32, data.len() as u32 + extra, 5, 4] {
        f.extend(h32(v)); // PT_LOAD, offset, vaddr, paddr, filesz, memsz, flags R+X, align
    }
    f.extend(data);
    f
}

#[test]
fn hello_world_prints_and_exits_zero() {
    let o = emu(&["bare", &fixture("hello.bin")]);
    assert_eq!(code(&o), 0);
    let text = stdout(&o);
    assert!(text.contains("console (13 bytes): \"Hello, world\\n\""), "{text}");
    assert!(text.contains("end exit (code 0)  31 instructions"), "{text}");
}

#[test]
fn json_schema_is_stable() {
    let (v, status) = bare_json(&[&fixture("hello.bin"), "--dump", "0x534000:4"]);
    assert_eq!(status, 0);
    let keys: Vec<&str> = v.as_object().unwrap().keys().map(String::as_str).collect();
    assert_eq!(
        keys,
        ["board", "console", "dumps", "end", "exit_code", "image", "instructions", "pc", "registers", "schema"]
    );
    assert_eq!(v["schema"], "emu.bare/1");
    assert_eq!(v["board"], "bare-aeon");
    assert_eq!(v["end"]["reason"], "exit");
    assert_eq!((v["exit_code"].as_u64(), v["end"]["status"].as_u64()), (Some(0), Some(0)));
    assert_eq!(v["console"]["text"], "Hello, world\\n");
    assert_eq!(v["console"]["hex"], "48656c6c6f2c20776f726c640a");
    assert_eq!(v["console"]["bytes"], 13);
    assert_eq!(v["registers"].as_object().unwrap().len(), 32);
    assert_eq!(v["registers"]["r1"], 0x80_0000);
    assert_eq!(v["registers"]["r9"], 0x0fff_ffe0);
    let image = &v["image"];
    let ikeys: Vec<&str> = image.as_object().unwrap().keys().map(String::as_str).collect();
    assert_eq!(ikeys, ["args", "elf_header_order", "entry", "format", "path", "ranges", "sp"]);
    assert_eq!((image["format"].as_str(), image["entry"].as_u64()), (Some("raw"), Some(0x53_4000)));
    assert_eq!(v["dumps"][0]["addr"], 0x53_4000);
    assert_eq!(v["dumps"][0]["hex"].as_str().unwrap().len(), 8);
}

#[test]
fn loop_with_call_returns_to_the_park_address() {
    let (v, status) = bare_json(&[&fixture("loop.bin")]);
    assert_eq!(status, 0);
    assert_eq!(v["end"]["reason"], "park");
    assert_eq!(v["exit_code"], Value::Null);
    assert_eq!((v["registers"]["r11"].as_u64(), v["instructions"].as_u64()), (Some(55), Some(55)));
    assert_eq!(v["pc"], 0x0fff_ffe0);
}

#[test]
fn bad_address_is_a_fault_with_exit_1() {
    let (v, status) = bare_json(&[&fixture("fault.bin")]);
    assert_eq!(status, 1);
    assert_eq!(v["end"]["reason"], "fault");
    assert!(v["end"]["detail"].as_str().unwrap().contains("0x30000000"), "{v}");
    assert_eq!(v["pc"], 0x53_4006, "the pc stays at the faulting store");
    assert_eq!(v["instructions"], 2);
}

#[test]
fn instruction_budget_ends_the_run_with_exit_3() {
    let (v, status) = bare_json(&[&fixture("spin.bin"), "--max-insns", "500"]);
    assert_eq!((status, v["end"]["reason"].as_str(), v["instructions"].as_u64()), (3, Some("max-insns"), Some(500)));
}

#[test]
fn arguments_reach_the_program_and_a_nonzero_exit_code_is_status_4() {
    let (v, status) = bare_json(&[&fixture("exitarg.bin"), "--arg", "r3=7"]);
    assert_eq!((status, v["exit_code"].as_u64(), v["end"]["reason"].as_str()), (4, Some(7), Some("exit")));
    assert_eq!(v["image"]["args"][0]["register"], "r3");
    assert_eq!(bare_json(&[&fixture("exitarg.bin"), "--arg", "r3=0"]).1, 0);
}

#[test]
fn raw_load_entry_and_sp_options() {
    let (v, status) =
        bare_json(&[&fixture("loop.bin"), "--load", "0x600000", "--entry", "0x600000", "--sp", "0x700000"]);
    assert_eq!(status, 0);
    assert_eq!((v["image"]["entry"].as_u64(), v["registers"]["r1"].as_u64()), (Some(0x60_0000), Some(0x70_0000)));
    // A load outside RAM and a write to r0 are usage errors.
    assert_eq!(code(&emu(&["bare", &fixture("loop.bin"), "--load", "0x30000000"])), 2);
    assert_eq!(code(&emu(&["bare", &fixture("loop.bin"), "--arg", "r0=1"])), 2);
}

#[test]
fn elf_executables_load_in_both_header_byte_orders() {
    let dir = scratch("bare_elf");
    let hello = emu_core::dump::read(fixture("hello.bin")).unwrap();
    for (little, name) in [(true, "le.elf"), (false, "be.elf")] {
        let path = dir.join(name);
        std::fs::write(&path, elf(little, 0x8466, 0x53_4000, &hello, 16)).unwrap();
        let (v, status) = bare_json(&[path.to_str().unwrap()]);
        assert_eq!(status, 0, "{name}: {v}");
        assert_eq!(v["console"]["text"], "Hello, world\\n");
        assert_eq!(v["image"]["format"], "elf");
        assert_eq!(v["image"]["elf_header_order"], if little { "little" } else { "big" });
        assert_eq!(v["image"]["ranges"][0]["len"], hello.len() + 16, "the bss tail is placed too");
    }
    // A foreign machine, a relocatable object and raw bytes read as ELF are refused.
    let path = dir.join("other.elf");
    std::fs::write(&path, elf(true, 40, 0x53_4000, &hello, 0)).unwrap();
    let o = emu(&["bare", path.to_str().unwrap()]);
    assert_eq!(code(&o), 2);
    assert!(String::from_utf8_lossy(&o.stderr).contains("not EM_AEON"));
    let mut rel = elf(true, 0x8466, 0x53_4000, &hello, 0);
    rel[16] = 1;
    std::fs::write(&path, rel).unwrap();
    assert_eq!(code(&emu(&["bare", path.to_str().unwrap()])), 2);
    assert_eq!(code(&emu(&["bare", &fixture("hello.bin"), "--format", "elf"])), 2, "raw bytes are not an ELF");
}

#[test]
fn a_board_without_a_harness_is_refused() {
    let o = emu(&["bare", &fixture("hello.bin"), "--board", "dell-up2718q"]);
    assert_eq!(code(&o), 2);
    assert!(String::from_utf8_lossy(&o.stderr).contains("$.harness"));
}
