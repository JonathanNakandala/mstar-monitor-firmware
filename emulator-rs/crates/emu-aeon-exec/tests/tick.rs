//! The tick-timer interrupt at the executor level (`src/tick.rs`) [I: vendor simulator, silicon unconfirmed]. Test
//! programs were compared with recorded simulator results, which are not in this repository; this file pins the delivery rule on the step and block paths.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::cast_possible_truncation)]

use emu_aeon_exec::{Cpu, CpuMemory, TICK, VECTOR_BASE, VECTOR_STRIDE};
use emu_bus::MemoryMap;
use emu_core::{Addr, Spr, Width};

const AT: u32 = 0x30_0000;
const SR: u16 = 0x11;
const EPCR: u16 = 0x20;
const ESR: u16 = 0x40;
const TTMR: u16 = 0x5000;
/// `bt.ei` and `bn.ori r2,r2,1` (our own programs, hex).
const EI: [u8; 2] = [0x84, 0x01];
const ORI: [u8; 3] = [0x50, 0x42, 0x01];
const HANDLER: u32 = VECTOR_BASE + VECTOR_STRIDE * TICK;

fn machine(code: &[u8]) -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(AT + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.pc = AT;
    cpu.sprs.set(SR, 0x8001);
    cpu.sprs.set(TTMR, 0xA000_0014);
    (cpu, map)
}

#[test]
fn a_pending_tick_is_taken_right_after_ei_in_block_and_step_mode() {
    for block in [false, true] {
        let (mut cpu, mut map) = machine(&[&EI[..], &ORI, &ORI].concat());
        cpu.raise_tick();
        assert_eq!(cpu.sprs.get(TTMR), 0xB000_0014, "expiry sets IP");
        let run = |cpu: &mut Cpu, map: &mut MemoryMap| if block { cpu.step_block(map) } else { cpu.step(map) };
        run(&mut cpu, &mut map).unwrap();
        if !block {
            assert_eq!((cpu.pc, cpu.icount), (AT + 2, 1), "ei ran; the tick comes before the next instruction");
            run(&mut cpu, &mut map).unwrap();
        }
        assert_eq!((cpu.pc, cpu.icount), (HANDLER, 1), "entry is not an instruction (block {block})");
        assert_eq!((cpu.sprs.get(EPCR), cpu.sprs.get(ESR), cpu.sprs.get(SR)), (AT + 2, 0x8007, 0x8001));
        assert_eq!(cpu.exceptions, [(TICK, AT + 2)]);
        assert!(cpu.tick_pending(), "entry does not clear the pending tick");
    }
}

#[test]
fn nothing_is_taken_without_tee_or_without_a_pending_tick() {
    let (mut cpu, mut map) = machine(&[&ORI[..], &ORI, &ORI].concat());
    cpu.raise_tick();
    for n in 1..=3u64 {
        cpu.step(&mut map).unwrap();
        assert_eq!(cpu.icount, n, "TEE clear: the tick stays pending");
    }
    let (mut cpu, mut map) = machine(&[&EI[..], &ORI].concat());
    cpu.step(&mut map).unwrap();
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.exceptions.len()), (AT + 5, 0), "ei with nothing pending: no entry");
}

#[test]
fn iee_alone_does_not_gate_and_rfe_style_restore_takes_the_tick_again_at_once() {
    let (mut cpu, mut map) = machine(&[&ORI[..], &ORI].concat());
    cpu.raise_tick();
    cpu.sprs.set(SR, 0x8005);
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.pc, AT + 3, "IEE alone: executed normally");
    cpu.sprs.set(SR, 0x8003);
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.sprs.get(EPCR)), (HANDLER, AT + 3));
    cpu.sprs.set(SR, cpu.sprs.get(ESR));
    cpu.pc = cpu.sprs.get(EPCR);
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.pc, cpu.icount, cpu.exceptions.len()), (HANDLER, 1, 2), "taken again before the instruction runs");
}

#[test]
fn a_ttmr_write_drops_the_pending_tick_unless_it_writes_mode_zero_with_ie() {
    for (value, kept) in [(0u32, false), (0x2000_0000, true), (0x8000_0014, false)] {
        let (mut cpu, _map) = machine(&[]);
        cpu.raise_tick();
        cpu.set_spr(Spr(TTMR), value).unwrap();
        assert_eq!(cpu.tick_pending(), kept, "{value:#x}");
    }
}
