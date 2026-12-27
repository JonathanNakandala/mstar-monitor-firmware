//! A divide by zero under `TrapConfig::div_zero` raises vector 2 as the vendor simulator does [I: vendor simulator,
//! silicon unconfirmed]; without the switch the run still stops. Each form was compared with recorded simulator
//! results, which are not in this repository; this file pins the entry state and the handler round trip.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::unreadable_literal, clippy::cast_possible_truncation)]

use emu_aeon_exec::{Cpu, CpuMemory, DIV_ZERO, Quirks};
use emu_bus::MemoryMap;
use emu_core::{Addr, EmuError, Width};

const AT: u32 = 0x30_0000;
const EPCR: u16 = 0x20;
const ESR: u16 = 0x40;
const SR: u16 = 0x11;
const EEAR: u16 = 0x30;
/// `bn.div r6,r4,r5`, `bn.divu r6,r4,r5` and `bg.divl r6,r4,r5,2`, `bg.divlr r6,r4,r5,0` (our own programs, hex).
const DIV: [u8; 3] = [0x40, 0xc4, 0x28];
const DIVU: [u8; 3] = [0x40, 0xc4, 0x29];
const DIVL: [u8; 4] = [0xa0, 0xc4, 0x28, 0x40];
const DIVLR: [u8; 4] = [0xa0, 0xc4, 0x28, 0x01];
/// The recorded program of `dz_bn.div_64` (a `bn.div` of 100 by 0 with a stub at vector 2 that resumes after it) and
/// the stub, as in `fixtures/s4_div0.tsv`; r20 = vector, r21 = EPCR minus the base, r23 = ESR, r24 = SR afterwards.
const PROGRAM: &str = "e40000088b891f5c0b40c428504001538000534000532000512000";
const STUB: &str = "528002c2a0040742b5e5c2c00607c2e00807c3000227c34004058400";

fn machine(code: &[u8], at: u32) -> (Cpu, MemoryMap) {
    let mut map = MemoryMap::new(vec![0; 0x100_0000]).unwrap();
    map.control().set_xip(false);
    for (i, b) in code.iter().enumerate() {
        map.store(Addr::new(at + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    let mut cpu = Cpu::new();
    cpu.quirks = Quirks { ext_insn: true, ..Quirks::default() };
    cpu.pc = at;
    (cpu, map)
}

fn hex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).unwrap()).collect()
}

#[test]
fn without_the_switch_every_divide_form_still_stops_the_run() {
    for code in [&DIV[..], &DIVU, &DIVL, &DIVLR] {
        let (mut cpu, mut map) = machine(code, AT);
        cpu.r[4] = 100;
        assert!(
            matches!(cpu.step(&mut map), Err(EmuError::Stuck(m)) if m.starts_with("division by zero")),
            "{code:x?}"
        );
        assert_eq!((cpu.pc, cpu.icount, cpu.exceptions.len()), (AT, 0, 0));
    }
}

#[test]
fn with_the_switch_every_divide_form_enters_vector_2_and_leaves_state_alone() {
    for code in [&DIV[..], &DIVU, &DIVL, &DIVLR] {
        for block in [false, true] {
            let (mut cpu, mut map) = machine(&[code, &[0; 8]].concat(), AT);
            cpu.traps.div_zero = true;
            (cpu.r[4], cpu.r[6], cpu.f) = (100, 0x1357_2468, [1, 1, 0]);
            cpu.sprs.set(SR, 0x8007);
            cpu.sprs.set(EEAR, 0x1234);
            if block { cpu.step_block(&mut map) } else { cpu.step(&mut map) }.unwrap();
            assert_eq!((cpu.pc, cpu.icount), (0x20_0200, 1), "{code:x?}");
            assert_eq!(cpu.exceptions, [(DIV_ZERO, AT)]);
            assert_eq!(
                (cpu.sprs.get(EPCR), cpu.sprs.get(ESR)),
                (AT, 0x8007 | 0x600),
                "EPCR the divide; ESR the SR with F and CY"
            );
            assert_eq!(cpu.sprs.get(SR) & 6, 0, "TEE and IEE are cleared on entry");
            assert_eq!(cpu.sprs.get(EEAR), AT, "EEAR is the divide's address, as EPCR (vendor simulator)");
            assert_eq!((cpu.r[6], cpu.f), (0x1357_2468, [1, 1, 0]), "rD, F and CY untouched");
        }
    }
}

#[test]
fn epcr_after_saves_the_next_instruction() {
    for (code, len) in [(&DIV[..], 3), (&DIVL, 4)] {
        let (mut cpu, mut map) = machine(&[code, &[0; 8]].concat(), AT);
        (cpu.traps.div_zero, cpu.traps.epcr_after) = (true, true);
        cpu.step(&mut map).unwrap();
        assert_eq!(cpu.sprs.get(EPCR), AT + len);
    }
}

#[test]
fn a_non_zero_divisor_and_int_min_over_minus_one_take_no_exception() {
    let (mut cpu, mut map) = machine(&[&DIV[..], &DIV, &DIVU].concat(), AT);
    cpu.traps.div_zero = true;
    (cpu.r[4], cpu.r[5]) = (100, 7);
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.r[6], cpu.exceptions.len()), (14, 0));
    (cpu.r[4], cpu.r[5]) = (0x8000_0000, u32::MAX);
    cpu.step(&mut map).unwrap();
    assert_eq!((cpu.r[6], cpu.exceptions.len()), (0x8000_0000, 0), "INT_MIN / -1 wraps, no exception [I]");
    cpu.step(&mut map).unwrap();
    assert_eq!(cpu.r[6], 0, "0x80000000 / 0xffffffff unsigned");
}

#[test]
fn a_handler_at_vector_2_sees_the_state_and_returns_past_the_divide() {
    let mut code = hex(PROGRAM);
    code.resize(0x40, 0);
    let (mut cpu, mut map) = machine(&code, AT);
    for (i, b) in hex(STUB).iter().enumerate() {
        map.store(Addr::new(0x20_0200 + i as u32), Width::Byte, u32::from(*b)).unwrap();
    }
    cpu.traps.div_zero = true;
    (cpu.r[4], cpu.r[6]) = (100, 0x1357_2468);
    cpu.sprs.set(SR, 0x8001);
    let end = AT + hex(PROGRAM).len() as u32;
    let mut guard = 0;
    while cpu.pc != end {
        cpu.step(&mut map).unwrap();
        guard += 1;
        assert!(guard < 100, "the handler did not return");
    }
    // the program zeroes r28, r26, r25 and r9 at its end; r2 is only set when the divide did not trap
    assert_eq!((cpu.r[20], cpu.r[21], cpu.r[23], cpu.r[24]), (2, 5, 0x8001, 0x8001));
    assert_eq!((cpu.r[2], cpu.r[6]), (0, 0x1357_2468), "the divide was skipped and rD untouched");
    assert_eq!(cpu.exceptions, [(DIV_ZERO, AT + 9)]);
}
