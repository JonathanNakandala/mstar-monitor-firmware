//! `EMU_FAULT_DIR`: the places the vendor simulator would fault on are written down, with the trap switches off too.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

mod common;

use common::{code, scratch};
use std::process::Command;

/// `(pc, kind, address)` of every line the run wrote.
fn audit(name: &str, case: &str) -> Vec<(String, String, String)> {
    let dir = scratch(name);
    let input = dir.join("case.tsv");
    std::fs::write(&input, format!("{case}\n")).unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_emu"))
        .args(["insn-run", input.to_str().unwrap()])
        .env("EMU_FAULT_DIR", &dir)
        .output()
        .unwrap();
    assert_eq!(code(&out), 0, "{}", String::from_utf8_lossy(&out.stderr));
    let mut rows = Vec::new();
    for entry in std::fs::read_dir(&dir).unwrap() {
        let path = entry.unwrap().path();
        if path.file_name().unwrap().to_string_lossy().starts_with("fault-") {
            for line in std::fs::read_to_string(path).unwrap().lines() {
                let f: Vec<&str> = line.split('\t').collect();
                rows.push((f[1].to_owned(), f[2].to_owned(), f[3].to_owned()));
            }
        }
    }
    rows
}

fn row(pc: &str, kind: &str, addr: &str) -> (String, String, String) {
    (pc.to_owned(), kind.to_owned(), addr.to_owned())
}

#[test]
fn an_unaligned_load_is_written_down_and_an_aligned_one_is_not() {
    // bn.lwz r3,0(r1)
    let odd = audit("fault_load", "a\t0c6102\t1=2008001\t0\t0\t0\t-");
    assert_eq!(odd, [row("b0000000", "load4", "2008001")]);
    assert!(audit("fault_none", "a\t0c6102\t1=2008000\t0\t0\t0\t-").is_empty());
}

#[test]
fn a_divide_by_zero_is_written_down() {
    // bn.div r3,r3,r4 with r4 = 0
    assert_eq!(audit("fault_div", "a\t406320\t3=7\t0\t0\t0\ttrap_div_zero"), [row("b0000000", "div0", "0")]);
}
