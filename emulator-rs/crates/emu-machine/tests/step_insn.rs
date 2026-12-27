//! The single step that honours the machine's hooks and the instruction-level watch stop.
//!
//! The Python references are the reference emulator's `target` (a step is `Cpu.run(limit=0)` with the block limit forced
//! to 1; with a watch armed the block limit stays 1) and the reference emulator's `cpu` `Cpu.run` (per pass: tick, hook at
//! `pc`, a redirect starts a new pass, then one block). The Python core cannot be run in this repository's test
//! environment without a Ghidra install, so the expected values below are what that loop gives by construction: a
//! stand-in redirect costs no `icount` and the step then runs one instruction at the target.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::unreadable_literal)]

mod common;

use emu_aeon_exec::HookAction;
use emu_machine::reservation::LOAD;
use emu_machine::{Machine, WATCH_READ, WATCH_WRITE, WatchAction, registers_path};

/// bg.movhi r7,hi; bg.ori r7,r7,lo; bn.sw 0(r7),r0; bt.jr r9 (4 + 4 + 3 + 2 bytes, vendor-assembled shape of the
/// reservation test): the store is the third instruction, the `jr` ends the block.
fn module(target: u32) -> Vec<u8> {
    let mut v: Vec<u8> =
        (0..26).step_by(2).map(|i| u8::from_str_radix(&"c0e00a81c8e724ec0c07008529"[i..i + 2], 16).unwrap()).collect();
    v[0..4].copy_from_slice(&(0xc0e0_0000u32 | ((target >> 16) << 5 | 1)).to_be_bytes());
    v[4..8].copy_from_slice(&(0xc8e7_0000u32 | (target & 0xFFFF)).to_be_bytes());
    v
}

const TARGET: u32 = 0x0060_0000;
const STORE_PC: u32 = LOAD + 8;

fn machine() -> Option<Machine> {
    registers_path()?;
    let mut m = Machine::from_flash(&vec![0u8; 0x0100_0000]).unwrap();
    m.map.control().set_xip(false);
    m.write_memory(LOAD, &module(TARGET)).unwrap();
    m.cpu.pc = LOAD;
    m.cpu.r[9] = Machine::CALL_RETURN;
    Some(m)
}

#[test]
fn a_step_is_one_instruction_each() {
    let Some(mut m) = machine() else { return };
    let start = m.cpu.icount;
    for (n, want) in [LOAD + 4, STORE_PC, STORE_PC + 3, Machine::CALL_RETURN].into_iter().enumerate() {
        assert!(m.step_insn().unwrap());
        assert_eq!((m.cpu.pc, m.cpu.icount - start), (want, n as u64 + 1));
    }
    assert_eq!(m.cpu.r[7], TARGET);
}

#[test]
fn a_step_from_a_stand_in_counts_with_the_instruction_that_follows() {
    let Some(mut m) = machine() else { return };
    // A stand-in at the store: it redirects to the `jr` (as the delay routines redirect to r9) and costs no instruction.
    m.write_memory(TARGET, &[0xA5; 4]).unwrap();
    m.cpu.add_hook(STORE_PC, Box::new(|_, _| Ok(HookAction::Goto(STORE_PC + 3))));
    m.cpu.pc = STORE_PC;
    let start = m.cpu.icount;
    assert!(m.step_insn().unwrap());
    // Python: the hook redirects, the next pass runs the `jr` (one instruction), the pc is its target.
    assert_eq!((m.cpu.pc, m.cpu.icount - start), (Machine::CALL_RETURN, 1));
    assert_eq!(m.read_memory(TARGET, 4).unwrap(), [0xA5; 4], "the store the stand-in replaced did not run");
    // The block step (the old workaround for a gdb step) runs the whole block at the redirect target: from the stand-in
    // at the first instruction it runs the module's four instructions, not one.
    let mut block = machine().unwrap();
    block.cpu.add_hook(LOAD, Box::new(|_, _| Ok(HookAction::Goto(LOAD + 4))));
    block.step(1).unwrap();
    assert_eq!((block.cpu.pc, block.cpu.icount), (Machine::CALL_RETURN, 3));
    let mut one = machine().unwrap();
    one.cpu.add_hook(LOAD, Box::new(|_, _| Ok(HookAction::Goto(LOAD + 4))));
    assert!(one.step_insn().unwrap());
    assert_eq!((one.cpu.pc, one.cpu.icount), (STORE_PC, 1), "step_insn: the one instruction after the redirect");
}

#[test]
fn a_hook_that_stops_ends_the_step_before_the_instruction() {
    let Some(mut m) = machine() else { return };
    m.cpu.add_hook(LOAD, Box::new(|_, _| Ok(HookAction::Stop)));
    let start = m.cpu.icount;
    assert!(!m.step_insn().unwrap());
    assert_eq!((m.cpu.pc, m.cpu.icount), (LOAD, start));
}

#[test]
fn a_stop_watch_ends_the_run_at_the_block_end_unless_exact() {
    let Some(mut m) = machine() else { return };
    m.add_watch(TARGET, 4, WATCH_WRITE, WatchAction::Stop).unwrap();
    let start = m.cpu.icount;
    m.call(LOAD, &[], &[], 100).unwrap();
    let hit = m.watch_stop().unwrap();
    // Block mode: the hit carries the block start and the run ends at the end of the block, after the `jr`.
    assert_eq!((hit.pc, hit.icount, m.cpu.pc), (LOAD, start, Machine::CALL_RETURN));

    let mut e = machine().unwrap();
    e.set_exact_watch_stop(true);
    e.add_watch(TARGET, 4, WATCH_WRITE, WatchAction::Stop).unwrap();
    let start = e.cpu.icount;
    // As the Python target with a watch armed: the run ends right after the store, at the next instruction.
    e.call(LOAD, &[], &[], 100).unwrap();
    let hit = e.watch_stop().unwrap();
    assert_eq!((hit.pc, hit.icount, hit.addr, hit.write), (LOAD, start, TARGET, true));
    assert_eq!((e.cpu.pc, e.cpu.icount - start), (STORE_PC + 3, 3));
}

#[test]
fn exact_mode_without_a_stop_watch_runs_blocks() {
    let Some(mut m) = machine() else { return };
    m.set_exact_watch_stop(true);
    m.add_watch(TARGET, 4, WATCH_WRITE, WatchAction::Log).unwrap(); // a log watch does not stop: no reason to slow down
    m.call(LOAD, &[], &[], 100).unwrap();
    assert_eq!((m.cpu.pc, m.cpu.icount), (Machine::CALL_RETURN, 4));
    assert_eq!(m.watch_hits().len(), 1);
}

#[test]
fn a_step_over_a_watched_store_reports_the_hit() {
    let Some(mut m) = machine() else { return };
    m.add_watch(TARGET, 4, WATCH_WRITE, WatchAction::Stop).unwrap();
    assert!(m.step_insn().unwrap() && m.watch_stop().is_none());
    assert!(m.step_insn().unwrap() && m.watch_stop().is_none());
    assert!(m.step_insn().unwrap());
    assert_eq!(m.watch_stop().map(|h| (h.pc, h.addr)), Some((STORE_PC, TARGET)));
    assert!(m.step_insn().unwrap() && m.watch_stop().is_none(), "the next step clears the stop");
}

/// A stop watch in exact mode that never hits leaves the run exactly as the plain run: the same blocks, the same tick
/// boundaries (one-instruction passes would not: the boot's remap of low memory, a few thousand instructions in, makes
/// the instructions after it be fetched afresh instead of decoded ahead with the block). Firmware, `#[ignore]`d.
#[test]
#[ignore = "boots the stock image"]
fn exact_mode_keeps_the_trajectory_of_the_plain_run() {
    let Some(image) = common::stock_image() else { return };
    let (mut a, mut b) = (Machine::from_flash(&image).unwrap(), Machine::from_flash(&image).unwrap());
    b.set_exact_watch_stop(true);
    b.add_watch(0xB000_0200, 4, WATCH_READ, WatchAction::Stop).unwrap(); // never read in the first 3 M instructions
    for _ in 0..30 {
        a.step(100_000).unwrap();
        b.step(100_000).unwrap();
        assert_eq!((a.cpu.icount, a.cpu.pc, a.cpu.r), (b.cpu.icount, b.cpu.pc, b.cpu.r));
    }
    assert!(b.watch_stop().is_none() && a.cpu.icount >= 3_000_000);
}
