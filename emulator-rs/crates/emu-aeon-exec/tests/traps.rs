//! Exceptions, hooks and the run loop: the scenarios of the reference emulator on the Rust core.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::unreadable_literal,
    clippy::similar_names,
    clippy::case_sensitive_file_extension_comparisons,
    clippy::cast_precision_loss,
    clippy::indexing_slicing,
    clippy::format_collect,
    clippy::too_many_lines,
    clippy::manual_is_multiple_of
)]

use emu_aeon_exec::{ALIGNMENT, Cpu, CpuMemory, HookAction, ILLEGAL};
use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, Width};

const EPCR: u32 = 0x20;
const ESR: u32 = 0x40;
const SR: u16 = 0x11;
const EEAR: u16 = 0x30;
const SR_BEFORE: u32 = 0x8007;

/// ESR holds the SR the trap interrupted, and TEE and IEE (bits 1 and 2) are off in the live SR.
fn assert_entry_state(cpu: &Cpu) {
    assert_eq!(cpu.sprs.get(ESR as u16), SR_BEFORE, "ESR is the SR before entry");
    assert_eq!(cpu.sprs.get(SR) & 6, 0, "TEE and IEE are cleared on entry");
    assert_eq!(cpu.sprs.get(SR) & !6 & !1, SR_BEFORE & !6 & !1, "no other SR bit but the supervisor bit changes");
}

fn machine(code: &[u8], at: u32) -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(at + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.pc = at;
    (cpu, map)
}

fn hex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

#[test]
fn rfe_returns_to_epcr_and_restores_sr() {
    let (mut cpu, mut map) = machine(&hex("8400"), 0x30_0000);
    cpu.sprs.set(EPCR as u16, 0x40_1234);
    cpu.sprs.set(ESR as u16, 0x8007);
    cpu.sprs.set(0x11, 1);
    cpu.step_block(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.sprs.get(0x11)), (0x40_1234, 0x8007));
}

#[test]
fn without_the_switch_an_unused_form_stops_the_run() {
    let (mut cpu, mut map) = machine(&[hex("3c0003"), vec![0; 8]].concat(), 0x30_0000);
    assert!(matches!(cpu.step_block(&mut map), Err(EmuError::UnknownInstruction { .. })));
}

#[test]
fn with_the_switch_an_unused_form_raises_vector_7() {
    let (mut cpu, mut map) = machine(&[hex("3c0003"), vec![0; 8]].concat(), 0x30_0000);
    cpu.traps.illegal = true;
    cpu.sprs.set(SR, SR_BEFORE);
    cpu.step_block(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.sprs.get(EPCR as u16), cpu.icount), (0x20_0700, 0x30_0000, 1));
    assert_entry_state(&cpu);
    assert_eq!(cpu.exceptions, [(ILLEGAL, 0x30_0000)]);
    // the same through `step`, and EPCR after the instruction when asked (a three-byte form)
    let (mut cpu, mut map) = machine(&[hex("3c0003"), vec![0; 8]].concat(), 0x30_0000);
    cpu.traps.illegal = true;
    cpu.traps.epcr_after = true;
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.sprs.get(EPCR as u16)), (0x20_0700, 0x30_0003));
}

#[test]
fn an_odd_word_store_raises_vector_6() {
    // bg.movhi r7,0x46; bg.ori r7,r7,1; bn.sw 0(r7),r0; bt.jr r9. (The Python test writes the first word `c0e00046`,
    // which its SLEIGH module reads as an F-compare; it is not `movhi` in the vendor table, so the bytes here are.)
    let (mut cpu, mut map) = machine(&hex("c0e008c1c8e700010c07008529"), 0x30_0000);
    cpu.traps.alignment = true;
    cpu.sprs.set(SR, SR_BEFORE);
    cpu.step_block(&mut map).unwrap();
    assert_eq!(cpu.pc, 0x20_0600);
    assert_eq!(cpu.sprs.get(EEAR) & 0xffff, 1);
    assert_eq!(cpu.sprs.get(EEAR), 0x46_0001, "EEAR is the faulting address");
    assert_entry_state(&cpu);
    assert_eq!(cpu.exceptions, [(ALIGNMENT, 0x30_0008)]);
    assert_eq!(cpu.icount, 1, "Python counts 1 for an alignment trap, whatever ran before it in the block");
}

#[test]
fn a_bus_error_half_way_through_a_block_saves_the_faulting_instruction() {
    // r7 = 0x5424ec; sw 0(r7),r0 (a store to flash: a bus error while xip is on); r7 = 0x600000; jr r9
    let at = 0x200_0000;
    let (mut cpu, mut map) = machine(&hex("c0e00a81c8e724ec0c0700c0e00c018529"), at);
    map.control().set_xip(true);
    cpu.traps.bus_error = true;
    cpu.sprs.set(SR, SR_BEFORE);
    cpu.sprs.set(EEAR, 0x1234);
    cpu.step_block(&mut map).unwrap();
    assert_entry_state(&cpu);
    assert_eq!(cpu.sprs.get(EEAR), 0x54_24ec, "a bus error saves the faulting address, as the vendor simulator");
    assert_eq!((cpu.pc, cpu.exceptions.clone()), (0x20_0200, vec![(2, at + 8)]));
    assert_eq!((cpu.sprs.get(EPCR as u16), cpu.r[7], cpu.icount), (at + 8, 0x54_24ec, 3));
    // a handler that cures the fault and returns resumes at the store, not at the start of the block
    map.control().set_xip(false);
    cpu.pc = cpu.sprs.get(EPCR as u16);
    cpu.step_block(&mut map).unwrap();
    assert_eq!((cpu.r[7], cpu.icount), (0x60_0000, 3 + 3));
}

#[test]
fn a_bus_error_without_the_switch_stops_the_run() {
    let (mut cpu, mut map) = machine(&hex("c0e00a81c8e724ec0c0700c0e00c018529"), 0x200_0000);
    map.control().set_xip(true);
    assert!(matches!(cpu.step_block(&mut map), Err(EmuError::ReadOnlyStore(_))));
    assert_eq!(cpu.icount, 0, "an error leaves icount alone, as Python");
}

#[test]
fn a_hook_splits_a_block_and_runs_at_the_top_of_the_loop() {
    // zero bytes are `bn.nop`: a sled of 3-byte no-ops
    let (mut cpu, mut map) = machine(&[0u8; 0x400], 0x30_0000);
    cpu.add_hook(
        0x30_0006,
        Box::new(|c, _| {
            c.r[1] = 77;
            Ok(HookAction::Run)
        }),
    );
    cpu.step_block(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.icount, cpu.r[1]), (0x30_0006, 2, 0), "the block ends before the hooked address");
    let e = cpu.run_until(&mut map, &[], 100).unwrap_err();
    assert!(matches!(e, EmuError::Stuck(_)), "{e:?}");
    assert_eq!(cpu.r[1], 77);
    assert!(cpu.has_hook(0x30_0006), "a hook stays installed after it ran");
}

#[test]
fn a_hook_can_replace_a_routine_and_stop_the_run() {
    // jal 0x300010 (a routine with no code) then r3 is checked by the hook that stands in for it
    let (mut cpu, mut map) = machine(&hex("0000000000000000000000000000000000000000"), 0x30_0000);
    cpu.add_hook(
        0x30_0000,
        Box::new(|c, _| {
            c.r[9] = 0x30_0010;
            let back = c.return_from(42);
            Ok(HookAction::Goto(back))
        }),
    );
    cpu.add_hook(0x30_0010, Box::new(|_, _| Ok(HookAction::Stop)));
    assert_eq!(cpu.run_until(&mut map, &[], 1000), Ok(0x30_0010));
    assert_eq!((cpu.r[3], cpu.icount), (42, 0));
}

#[test]
fn run_until_stops_at_an_address_after_the_first_pass() {
    // nop; nop; bt.jr r9 (r9 = 0x300100)
    let (mut cpu, mut map) = machine(&hex("0000000000008529"), 0x30_0000);
    cpu.r[9] = 0x30_0100;
    assert_eq!(cpu.run_until(&mut map, &[0x30_0100, 0x30_0000], 100), Ok(0x30_0100));
    assert_eq!((cpu.icount, cpu.pc), (3, 0x30_0100));
}

#[test]
fn a_hook_may_remove_itself_and_the_nested_loop_honours_goto() {
    let (mut cpu, mut map) = machine(&[0u8; 0x100], 0x30_0000);
    cpu.add_hook(
        0x30_0000,
        Box::new(|c, _| {
            c.remove_hook(0x30_0000);
            Ok(HookAction::Goto(0x30_0030))
        }),
    );
    cpu.run_nested(&mut map, 0x30_0030, 100).unwrap();
    assert!(!cpu.has_hook(0x30_0000));
    assert_eq!((cpu.pc, cpu.icount), (0x30_0030, 0));
}

#[test]
fn event_runs_at_the_top_of_the_loop_once_due() {
    use std::cell::Cell;
    use std::rc::Rc;
    let (mut cpu, mut map) = machine(&hex("000000000000000000"), 0x30_0000);
    let calls = Rc::new(Cell::new(0));
    let seen = calls.clone();
    cpu.next_event = 0;
    cpu.set_event(Some(Box::new(move |c, _| {
        seen.set(seen.get() + 1);
        c.next_event = u64::MAX;
        Ok(())
    })));
    let _ = cpu.run_until(&mut map, &[0x30_0009], 10);
    assert_eq!(calls.get(), 1);
}
