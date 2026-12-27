//! `bt.ei` and `bt.di` set and clear SR bits 1 and 2 (TEE and IEE) as the vendor simulator does [I: vendor
//! simulator, silicon unconfirmed]. Test programs were compared with recorded simulator
//! results, which are not in this repository; this file pins the state change, block and step paths.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::cast_possible_truncation)]

use emu_aeon_exec::{Cpu, CpuMemory, DIV_ZERO};
use emu_bus::MemoryMap;
use emu_core::{Addr, Width};

const AT: u32 = 0x30_0000;
const SR: u16 = 0x11;
const ESR: u16 = 0x40;
/// `bt.ei`, `bt.di`, then `bn.divu r6,r4,r5` (our own programs, hex).
const EI: [u8; 2] = [0x84, 0x01];
const DI: [u8; 2] = [0x84, 0x02];
const DIVU: [u8; 3] = [0x40, 0xc4, 0x29];

fn machine(code: &[u8]) -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(AT + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.pc = AT;
    (cpu, map)
}

#[test]
fn ei_then_di_sets_then_clears_bits_1_and_2_in_step_and_block_mode() {
    for block in [false, true] {
        let (mut cpu, mut map) = machine(&[EI, DI].concat());
        cpu.sprs.set(SR, 0x8001);
        let run = |cpu: &mut Cpu, map: &mut MemoryMap| if block { cpu.step_block(map) } else { cpu.step(map) };
        run(&mut cpu, &mut map).unwrap();
        if !block {
            assert_eq!(cpu.sr() & 0x8007, 0x8007, "ei sets TEE and IEE");
            run(&mut cpu, &mut map).unwrap();
            assert_eq!(cpu.pc, AT + 4, "no delay slot, two bytes each");
        }
        assert_eq!(cpu.sr() & 0x8007, 0x8001, "di clears them");
    }
}

#[test]
fn an_exception_after_ei_saves_the_enabled_bits_and_clears_them_in_the_live_sr() {
    let (mut cpu, mut map) = machine(&[&EI[..], &DIVU].concat());
    cpu.traps.div_zero = true;
    cpu.sprs.set(SR, 0x8001);
    cpu.r[4] = 100;
    cpu.step(&mut map).unwrap();
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.exceptions, [(DIV_ZERO, AT + 2)]);
    assert_eq!(cpu.sprs.get(ESR), 0x8007, "the SR before entry, interrupts enabled");
    assert_eq!(cpu.sprs.get(SR) & 0x8007, 0x8001, "TEE and IEE cleared on entry");
}
