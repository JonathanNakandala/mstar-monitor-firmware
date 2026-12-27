//! The block cache keeps the behaviour of a cache-less core: it revalidates against the bytes, the hook set and the trap
//! switches.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::{Cpu, CpuMemory, HookAction};
use emu_bus::MemoryMap;
use emu_core::{Addr, Width};

const AT: u32 = 0x30_0000;
const RFE: [u8; 2] = [0x84, 0x00];

fn rig() -> (Cpu, MemoryMap) {
    let map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    let mut cpu = Cpu::new();
    cpu.pc = AT;
    cpu.sprs.set(0x20, 0x40_0000); // EPCR: where rfe returns
    (cpu, map)
}

fn poke(map: &mut MemoryMap, at: u32, bytes: &[u8]) {
    for (i, b) in bytes.iter().enumerate() {
        map.store(Addr::new(at + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
}

fn rerun(cpu: &mut Cpu, map: &mut MemoryMap) {
    cpu.pc = AT;
    cpu.icount = 0;
    cpu.step_block(map).unwrap();
}

#[test]
fn a_block_is_retranslated_when_its_code_changes() {
    let (mut cpu, mut map) = rig();
    rerun(&mut cpu, &mut map);
    assert_eq!((cpu.pc, cpu.icount), (AT + 64 * 3, 64), "a full block of nops");
    rerun(&mut cpu, &mut map);
    assert_eq!(cpu.icount, 64, "served from the cache");
    poke(&mut map, AT + 9, &RFE);
    rerun(&mut cpu, &mut map);
    assert_eq!((cpu.pc, cpu.icount), (0x40_0000, 4), "three nops and the rfe");
}

#[test]
fn adding_and_removing_a_hook_splits_and_rejoins_the_block() {
    let (mut cpu, mut map) = rig();
    rerun(&mut cpu, &mut map);
    cpu.add_hook(AT + 9, Box::new(|_: &mut Cpu, _: &mut dyn CpuMemory| Ok(HookAction::Run)));
    rerun(&mut cpu, &mut map);
    assert_eq!((cpu.pc, cpu.icount), (AT + 9, 3), "the block ends before the hooked address");
    assert!(cpu.remove_hook(AT + 9));
    rerun(&mut cpu, &mut map);
    assert_eq!(cpu.icount, 64);
}

#[test]
fn trap_switches_change_the_shape_of_a_cached_block() {
    let (mut cpu, mut map) = rig();
    poke(&mut map, AT + 6, &[0x3c, 0x00, 0x03]); // a form no instruction uses, after two nops
    cpu.traps.illegal = true;
    rerun(&mut cpu, &mut map);
    assert_eq!((cpu.pc, cpu.icount), (AT + 6, 2), "the block stops before the unused form");
    cpu.traps.illegal = false;
    cpu.pc = AT;
    assert!(cpu.step_block(&mut map).is_err(), "without the switch the unused form is an error again");
}

#[test]
fn executed_len_counts_each_translation_once() {
    let (mut cpu, mut map) = rig();
    rerun(&mut cpu, &mut map);
    let first = cpu.executed_len();
    rerun(&mut cpu, &mut map);
    assert_eq!(cpu.executed_len(), first, "a cache hit adds nothing");
    poke(&mut map, AT + 9, &RFE);
    rerun(&mut cpu, &mut map);
    assert!(cpu.executed_len() > first, "the new bytes are a new (address, bytes) pair");
}
