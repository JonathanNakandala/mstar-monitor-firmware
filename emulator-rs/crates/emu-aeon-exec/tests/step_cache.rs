//! The single-step decode memo (`decode_cache`) never serves a stale decode: the bytes are re-read on every step.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::Cpu;
use emu_bus::MemoryMap;
use emu_core::{Addr, Width};

const AT: u32 = 0x30_0000;
const RFE: [u8; 2] = [0x84, 0x00];

fn map() -> MemoryMap {
    let map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    map
}

fn poke(map: &mut MemoryMap, at: u32, bytes: &[u8]) {
    use emu_aeon_exec::CpuMemory;
    for (i, b) in bytes.iter().enumerate() {
        map.store(Addr::new(at + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
}

fn one_step(map: &mut MemoryMap) -> (u32, u64) {
    let mut cpu = Cpu::new();
    cpu.pc = AT;
    cpu.sprs.set(0x20, 0x40_0000); // EPCR: where rfe returns
    cpu.step(map).unwrap();
    (cpu.pc, cpu.icount)
}

#[test]
fn a_code_write_is_seen_by_the_next_step() {
    let mut m = map();
    assert_eq!(one_step(&mut m), (AT + 3, 1), "a nop (decode memoised here)");
    assert_eq!(one_step(&mut m), (AT + 3, 1), "served from the memo");
    poke(&mut m, AT, &RFE);
    assert_eq!(one_step(&mut m), (0x40_0000, 1), "the rewritten bytes decode afresh");
    poke(&mut m, AT, &[0, 0, 0, 0]);
    assert_eq!(one_step(&mut m), (AT + 3, 1), "and back");
}

#[test]
fn a_different_memory_at_the_same_pc_is_a_different_decode() {
    let (mut a, mut b) = (map(), map());
    poke(&mut b, AT, &RFE);
    for _ in 0..3 {
        assert_eq!(one_step(&mut a), (AT + 3, 1));
        assert_eq!(one_step(&mut b), (0x40_0000, 1));
    }
}

/// Cost probe (run with `--ignored` under `/usr/bin/time -l`): 20,000 cores, each stepped once, as a per-vector rig does.
#[test]
#[ignore = "cost probe"]
fn probe_one_core_per_vector() {
    let mut m = map();
    let mut total = 0u64;
    for _ in 0..20_000 {
        total += one_step(&mut m).1;
    }
    assert_eq!(total, 20_000);
}
