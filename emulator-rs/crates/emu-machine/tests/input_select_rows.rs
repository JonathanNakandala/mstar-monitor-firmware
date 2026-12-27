//! The sidecar `registers/dell-up2718q.input_select.registers.json` (OK on a Dell Input Select entry halted on
//! the unknown register 0xa02e6055). The rows are in the Dell table, graded, and unrelated addresses are still unknown.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_bus::Kind;
use emu_machine::embedded;
use emu_testkit::repo_file;

const GCP: [u32; 2] = [0xa02e_6055, 0xa02e_6455];
const MASKED: [u32; 4] = [0xa026_1409, 0xa026_1809, 0xa026_0409, 0xa02c_4e38];

#[test]
fn the_dell_table_has_the_input_select_rows_and_nothing_else_changed() {
    let t = embedded("dell-up2718q").unwrap().load_table().unwrap();
    for a in GCP.into_iter().chain(MASKED) {
        assert!(t.get(a).unwrap().access.allows(Kind::Read), "{a:#x}");
    }
    // The base table lists three of them write-only; they gain reads and keep their writes.
    for a in [0xa026_1409, 0xa026_1809, 0xa026_0409] {
        assert!(t.get(a).unwrap().access.allows(Kind::Write), "{a:#x}");
    }
    // The packet block of receiver 0 is read-only.
    assert!(!t.get(0xa02c_4e75).unwrap().access.allows(Kind::Write));
    // Unknown stays unknown: an address no sidecar lists still halts (the PIP/PBP registers of the later walk are the
    // Sidecar's since then).
    for a in [0xa020_5c40, 0xa020_5630_u32 + 0x100] {
        assert!(t.get(a).is_none(), "{a:#x} still halts");
    }
    // Other boards do not inherit the sidecar (their own `registers.extra`).
    let ktc = embedded("ktc-m27p20p").unwrap().load_table().unwrap();
    // 0xa02c4e38 is in the KTC table through its own sidecar (the DP connector is receiver 0), not this one.
    assert!(ktc.get(0xa02e_6055).is_none() && ktc.get(0xa02e_6455).is_none());
}

#[test]
fn the_sidecar_rows_are_graded_with_a_note() {
    let path = repo_file("emulator-rs/data/boards/registers/dell-up2718q.input_select.registers.json").unwrap();
    let rows: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let rows = rows.as_object().unwrap();
    assert_eq!(rows.len(), 34);
    for (a, r) in rows {
        assert!(r["grade"] == "I" && !r["note"].as_str().unwrap().is_empty(), "{a}");
    }
}
