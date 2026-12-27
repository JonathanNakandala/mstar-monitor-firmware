//! Tests end to end: hand-assembled AEON code on a machine with an empty flash, run through the real executor with
//! the recorder attached.
#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::unreadable_literal)]

use emu_machine::{Machine, TrustConfig, registers_path};
use serde_json::Value;

const TOP: u32 = 0x0054_0000;
const CALLEE: u32 = 0x200;
const END: u32 = 0x217;
/// A register the Dell table accepts and nothing models.
const REG: u32 = 0xA000_0714;

fn bytes(hex: &str) -> Vec<u8> {
    let h: String = hex.split_whitespace().collect();
    (0..h.len()).step_by(2).map(|i| u8::from_str_radix(&h[i..i + 2], 16).unwrap()).collect()
}

/// A caller calls a callee (8-byte frame) around `body` (9 bytes).
fn machine(body: &str) -> Option<Machine> {
    registers_path()?;
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    m.map.control().set_xip(false);
    m.cpu.r[1] = TOP;
    let jal = format!("{:08x}", 0xe400_0000u32 | (CALLEE - 0x106) << 1);
    m.write_memory(0x100, &bytes(&format!("1c21f0 0d210c {jal} 0d210e 1c2110 8529"))).unwrap();
    m.write_memory(CALLEE, &bytes(&format!("1c21f8 0d2104 {body} 0d2106 1c2108 8529"))).unwrap();
    Some(m)
}

/// `bn.beqi r3,0,+6; bn.lwz r3,0(r5); bn.sw 0(r5),r0`
const BRANCHY: &str = "206018 0c6502 0c0500";

fn run(range: (u32, u32), body: &str, calls: &[u32]) -> Option<Value> {
    let mut m = machine(body)?;
    m.start_trust(TrustConfig { ranges: vec![range] }).unwrap();
    for arg in calls {
        m.call(0x100, &[*arg, 0, REG], &[], 1000).unwrap();
    }
    Some(m.stop_trust().unwrap().to_json())
}

fn one<'a>(doc: &'a Value, list: &str, address: u32) -> &'a Value {
    doc[list].as_array().unwrap().iter().find(|v| v["address"] == address).unwrap()
}

#[test]
fn coverage_branches_an_assumed_read_and_a_latched_write() {
    let Some(d) = run((CALLEE, END), BRANCHY, &[1, 0]) else { return };
    assert_eq!(d["verdict"], "executed_with_assumed_inputs");
    assert_eq!(d["summary"]["insns_total"], d["summary"]["insns_executed"], "{d}");
    assert_eq!(d["summary"]["entries"], 2);
    assert_eq!(d["summary"]["branches_both_ways"], 1, "{d}");
    let read = one(&d, "register_reads", REG);
    assert_eq!((read["kind"].as_str(), read["assumed"].as_bool()), (Some("never-written"), Some(true)));
    assert_eq!(read["grade"], "U");
    assert!(read["row"].as_str().unwrap().contains("assumed_zero=true"), "{read}");
    let write = one(&d, "register_writes", REG);
    assert_eq!((write["consumed"].as_bool(), write["count"].as_u64()), (Some(false), Some(2)));
}

#[test]
fn a_one_sided_branch_and_an_unrun_instruction_are_reported() {
    let Some(d) = run((CALLEE, END), BRANCHY, &[0]) else { return };
    assert_eq!(d["summary"]["branches_one_way"], 1, "{d}");
    assert_eq!(d["ranges_detail"][0]["never_executed"][0][0], 0x209);
    assert_eq!(d["verdict"], "executed_no_assumed_inputs", "{d}");
}

#[test]
fn a_callee_of_the_range_is_in_scope_and_a_range_not_reached_says_so() {
    let Some(d) = run((0x100, 0x112), BRANCHY, &[1]) else { return };
    assert_eq!(one(&d, "register_reads", REG)["in_range"], false);
    assert_eq!(d["calls"][0]["target"], CALLEE);
    let Some(d) = run((0x400, 0x420), BRANCHY, &[1]) else { return };
    assert_eq!((d["verdict"].as_str(), d["register_reads"].as_array().unwrap().len()), (Some("not_executed"), 0));
}

#[test]
fn a_value_copied_from_an_assumed_register_is_marked_in_ram() {
    // bn.lwz r3,0(r5); bn.sw 0(r1),r3; bn.lwz r4,0(r1)
    let Some(d) = run((CALLEE, END), "0c6502 0c6100 0c8102", &[0]) else { return };
    let ram = one(&d, "ram_reads", TOP - 24);
    assert!(ram["why"].as_str().unwrap().contains("0xa0000714"), "{ram}");
}

#[test]
fn the_recorder_changes_nothing_and_bad_ranges_are_refused() {
    let Some(mut plain) = machine(BRANCHY) else { return };
    let mut watched = machine(BRANCHY).unwrap();
    watched.start_trust(TrustConfig { ranges: vec![(CALLEE, END)] }).unwrap();
    for m in [&mut plain, &mut watched] {
        m.call(0x100, &[1, 0, REG], &[], 1000).unwrap();
    }
    assert_eq!((plain.cpu.r, plain.cpu.icount, plain.cpu.pc), (watched.cpu.r, watched.cpu.icount, watched.cpu.pc));
    assert_eq!(plain.state_fields_with(false, true), watched.state_fields_with(false, true));
    assert!(TrustConfig::parse(&["0x200:0x100".into()]).is_err());
    assert!(TrustConfig::parse(&["0x100:0x90000000".into()]).is_err());
}
