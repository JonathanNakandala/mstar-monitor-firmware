//! Tests end to end: hand-assembled AEON code on a machine with an empty flash, run through the real executor with the
//! stack monitor attached. A clean call is clean; each wrong body is caught; the run is the same with and without it.
#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::unreadable_literal)]

use emu_machine::stack::Kind;
use emu_machine::{Machine, StackConfig, StackRegion, StackReport, registers_path};

const TOP: u32 = 0x0054_0000;
const CALLEE: u32 = 0x200;

fn bytes(hex: &str) -> Vec<u8> {
    let h: String = hex.split_whitespace().collect();
    (0..h.len()).step_by(2).map(|i| u8::from_str_radix(&h[i..i + 2], 16).unwrap()).collect()
}

/// A caller (16-byte frame, saves r9 at 0xc) calls a callee (8-byte frame, saves r9 at 4) around `body`.
fn machine(body: &str) -> Option<Machine> {
    registers_path()?;
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    m.map.control().set_xip(false);
    m.cpu.r[1] = TOP;
    // bn.addi r1,r1,-16; bn.sw 12(r1),r9; bg.jal 0x200; bn.lwz r9,12(r1); bn.addi r1,r1,16; bt.jr r9
    let jal = format!("{:08x}", 0xe400_0000u32 | (CALLEE - 0x106) << 1);
    m.write_memory(0x100, &bytes(&format!("1c21f0 0d210c {jal} 0d210e 1c2110 8529"))).unwrap();
    // bn.addi r1,r1,-8; bn.sw 4(r1),r9; BODY; bn.lwz r9,4(r1); bn.addi r1,r1,8; bt.jr r9
    m.write_memory(CALLEE, &bytes(&format!("1c21f8 0d2104 {body} 0d2106 1c2108 8529"))).unwrap();
    Some(m)
}

fn config(low: u32) -> StackConfig {
    let region = StackRegion { name: "main".into(), low, high: TOP, exclusive: true, arm_pc: None };
    StackConfig { regions: vec![region], ranges: vec![(CALLEE, CALLEE + 0x100)], stub_frame: 0 }
}

fn run(body: &str, low: u32) -> Option<StackReport> {
    let mut m = machine(body)?;
    m.start_stack_monitor(config(low));
    m.call(0x100, &[], &[], 1000).unwrap();
    m.stop_stack_monitor()
}

fn violations(body: &str, low: u32) -> Option<Vec<Kind>> {
    Some(run(body, low)?.findings.iter().filter(|f| f.violation).map(|f| f.kind).collect())
}

/// `bn.sw 0(r1),r0; bn.lwz r3,0(r1)`
const CLEAN: &str = "0c0100 0c6102";

#[test]
fn a_clean_call_reports_its_depth_and_frames() {
    let Some(r) = run(CLEAN, TOP - 0x1000) else { return };
    assert_eq!(r.violations(), 0, "{}", r.text());
    assert_eq!(r.contexts[0].depth, 24);
    assert_eq!((r.functions[0].entry, r.functions[0].frame, r.functions[0].calls), (CALLEE, 8, 1));
}

#[test]
fn every_wrong_body_is_caught() {
    let cases = [
        ("bn.sw -8(r1)", "0c01f8", Kind::WriteBelowSp),
        ("bn.sw 8(r1), the caller's frame", "0c0108", Kind::CallerFrame),
        ("bn.addi r5,r1,0x14; bn.sw 0(r5), the caller's saved r9", "1ca114 0c0500", Kind::ClobberedSave),
        ("bn.lwz r3,0(r1), never written", "0c6102", Kind::ReadBeforeWrite),
    ];
    for (what, body, kind) in cases {
        // the clobbered return address would not come back, so that body only needs the finding
        let Some(mut m) = machine(body) else { return };
        m.start_stack_monitor(config(TOP - 0x1000));
        let _ = m.call(0x100, &[], &[], 100);
        let r = m.stop_stack_monitor().unwrap();
        assert!(r.findings.iter().any(|f| f.violation && f.kind == kind), "{what}: {}", r.text());
    }
}

#[test]
fn a_stack_too_small_overflows() {
    let Some(v) = violations(CLEAN, TOP - 20) else { return };
    assert!(v.contains(&Kind::Overflow), "{v:?}");
}

#[test]
fn the_monitor_changes_nothing() {
    let Some(mut plain) = machine(CLEAN) else { return };
    let mut watched = machine(CLEAN).unwrap();
    watched.start_stack_monitor(config(TOP - 0x1000));
    for m in [&mut plain, &mut watched] {
        m.call(0x100, &[], &[], 1000).unwrap();
    }
    assert_eq!((plain.cpu.r, plain.cpu.icount, plain.cpu.pc), (watched.cpu.r, watched.cpu.icount, watched.cpu.pc));
    assert_eq!(plain.read_memory(TOP - 32, 32).unwrap(), watched.read_memory(TOP - 32, 32).unwrap());
}
