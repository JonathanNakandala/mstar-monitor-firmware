//! The Dell LED chain end to end in the emulator: `ld_tick` builds the packet, the driver starts the LDM-DMA, the MSPI
//! model clocks the frame out, and the bytes on the wire are compared with the duty formula applied to the
//! firmware's own zone buffer. Skipped when the Dell dump is absent. `cargo test --release -p emu-machine --test mspi_led`.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::unreadable_literal,
    clippy::cast_possible_truncation
)]

mod common;

use common::stock_image;
use emu_devices::ldm_dma::{LdmDma, LdmDmaPort};
use emu_devices::mspi::{Frame, Mspi, MspiPort, SharedWire, Wire};
use emu_machine::Machine;
use emu_machine::cache::{self, BootTarget};
use std::cell::RefCell;
use std::rc::Rc;

/// Label addresses of the application are run-time addresses minus this.
const B: u32 = 0x3800;
const LIMIT: u64 = 50_000_000;
// Run-time addresses of the functions the rig calls.
const LD_TICK: u32 = 0x23E096;
const DMA_BUFFER_GETTER: u32 = 0x23DE19;
const CONFIG_TO_REGISTERS: u32 = 0x2DA300 + B;
const SET_STRENGTH: u32 = 0x23A31A + B;
// RAM places.
const TICK_FLAG: u32 = 0x46BA06;
const LEVEL_WORD: u32 = 0x3BEA76;
const BUDGET_WORD: u32 = 0x3BEA78;
const LED_BUF: u32 = 0x4776F6;
const PACKET_MAP: u32 = 0x3BE6EE;
const STATS: u32 = 0x8000_0000 + 0x0CFC_2000;
// The temporal filter's previous output and its input: zeroed so the first map starts from black, not from the
// full-white state the filter boots with.
const FILTER_STATE: [u32; 2] = [0x4791F8, 0x47A3F8];
const ZONES: usize = 384;
const FRAME_LEN: usize = 794;

/// What the next frame on the wire must equal: the firmware sends update N while it computes update N + 1, because the
/// DMA starts on the second 1 kHz tick after the calculation ends and the harness returns right after the calculation.
struct Expect {
    level: u32,
    zones: Vec<u32>,
    budget: u64,
}

struct Rig {
    m: Machine,
    wire: SharedWire,
    ldm: Rc<RefCell<LdmDma>>,
    next: Expect,
}

impl Rig {
    /// The booted Dell with both devices attached, the strength set and the 24 start-up updates done.
    fn new() -> Option<Self> {
        let mut m = cache::booted(&stock_image()?, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
        m.call(DMA_BUFFER_GETTER, &[], &[], LIMIT).unwrap();
        let source = m.cpu.r[3];
        let wire = Wire::shared();
        let ldm = Rc::new(RefCell::new(LdmDma::new(Rc::clone(&wire))));
        ldm.borrow_mut().attach(m.map.dram(), source);
        m.add_port(Box::new(LdmDmaPort(Rc::clone(&ldm))));
        m.add_port(Box::new(MspiPort(Rc::new(RefCell::new(Mspi::new(Rc::clone(&wire)))))));
        m.call(CONFIG_TO_REGISTERS, &[], &[], LIMIT).unwrap();
        m.call(SET_STRENGTH, &[255], &[], LIMIT).unwrap();
        let next = Expect { level: 0, zones: vec![0; ZONES], budget: 0 };
        let mut rig = Self { m, wire, ldm, next };
        for _ in 0..24 {
            rig.tick();
        }
        Some(rig)
    }

    /// One LED interrupt (the tick flag the timer would set, then `ld_tick`). The machine's own 1 kHz tick handler runs
    /// the timer side of the driver (`0x23dd7d`) inside the call, so the previous packet goes out during this one.
    fn tick(&mut self) {
        self.m.write_memory(TICK_FLAG, &[1]).unwrap();
        self.m.call(LD_TICK, &[], &[], LIMIT).unwrap();
        let level = self.u16s(LEVEL_WORD, 1)[0];
        self.next = Expect { level, zones: self.u16s(LED_BUF, ZONES), budget: self.u32_at(BUDGET_WORD) };
    }

    fn frames(&self) -> usize {
        self.wire.borrow().frames.len()
    }

    fn set_level(&mut self, level: u32) {
        self.m.write_memory(LEVEL_WORD, &(level as u16).to_le_bytes()).unwrap();
    }

    fn set_stats(&mut self, avg: &[u8], peak: &[u8]) {
        let mut rows = vec![0u8; 16 * 64];
        for z in 0..ZONES {
            let at = (z / 24) * 64 + (z % 24) * 2;
            (rows[at], rows[at + 1]) = (avg[z], peak[z]);
        }
        self.m.write_memory(STATS, &rows).unwrap();
    }

    fn u16s(&self, addr: u32, n: usize) -> Vec<u32> {
        let raw = self.m.read_memory(addr, n * 2).unwrap();
        raw.chunks(2).map(|c| u32::from(c[0]) | u32::from(c[1]) << 8).collect()
    }

    fn u32_at(&self, addr: u32) -> u64 {
        let b = self.m.read_memory(addr, 4).unwrap();
        u64::from(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }
}

/// The duty formula of the send routine, per zone, with the power limit.
fn duties(level: u32, zones: &[u32], budget: u64) -> (Vec<u64>, bool) {
    let g = u64::from(level / 255);
    let mut d: Vec<u64> = zones.iter().map(|z| (g * u64::from(*z) / 257) * 1600 / 65535).collect();
    let sum: u64 = d.iter().sum();
    if sum > budget {
        for x in &mut d {
            *x = *x * budget / sum;
        }
    }
    (d, sum > budget)
}

/// Byte offset of each zone's duty in the packet: the table at RAM 0x3BE6EE.
fn offsets(rig: &Rig) -> Vec<usize> {
    rig.u16s(PACKET_MAP, ZONES)
        .iter()
        .map(|t| ((((t >> 8) << 4) + (t & 0xFF)).wrapping_sub(0x11) & 0xFFFF) as usize * 2 + 3)
        .collect()
}

/// Checks the frame layout and every duty byte; returns whether the power limit applied.
fn check_frame(f: &Frame, want: &Expect, map: &[usize]) -> bool {
    assert_eq!(f.bytes.len(), FRAME_LEN);
    assert_eq!(f.bytes[..3], [0xBF, 0x20, 0x37], "header: write to the chain, 32 bytes per chip, first duty register");
    assert!(f.bytes[3 + 768..].iter().all(|b| *b == 0), "23 trailing clocking bytes are zero");
    assert!(f.cs_low, "frame {} starts with chip select asserted", f.seq);
    let (d, limited) = duties(want.level, &want.zones, want.budget);
    for (z, d) in d.iter().enumerate() {
        assert_eq!(
            (f.bytes[map[z]], f.bytes[map[z] + 1]),
            ((d >> 4) as u8, (d >> 12) as u8),
            "frame {} zone {z}",
            f.seq
        );
    }
    limited
}

fn maps() -> Vec<(&'static str, u32, Vec<u8>, Vec<u8>)> {
    let white = vec![255u8; ZONES];
    let dim = vec![20u8; ZONES];
    let cube: Vec<u8> =
        (0..ZONES).map(|z| if (z % 24) / 6 == 1 && z / 24 >= 6 && z / 24 < 10 { 255 } else { 0 }).collect();
    let mut s = 12345u32;
    let random: Vec<u8> = (0..ZONES)
        .map(|_| {
            s = s.wrapping_mul(1_103_515_245).wrapping_add(12345);
            (s >> 16) as u8
        })
        .collect();
    let ramp: Vec<u8> = (0..ZONES).map(|z| ((z % 24) * 255 / 23) as u8).collect();
    let half: Vec<u8> = (0..ZONES).map(|z| if z % 24 < 12 { 255 } else { 0 }).collect();
    vec![
        ("dim", 25500, dim.clone(), dim),
        ("cube on black", 65025, cube.clone(), cube),
        ("white", 65025, white.clone(), white),
        ("random", 65025, random.clone(), random),
        ("ramp", 38250, ramp.clone(), ramp),
        ("left half white", 65025, half.clone(), half),
    ]
}

#[test]
fn start_up_sends_command_frames_then_the_stagger_and_duty_frames() {
    let Some(rig) = Rig::new() else { return };
    let w = rig.wire.borrow();
    let lens: Vec<usize> = w.frames.iter().map(|f| f.bytes.len()).collect();
    assert_eq!(lens.len(), 22, "the first frame goes out on the third update: {lens:?}");
    assert_eq!(lens.iter().filter(|n| **n == 26).count(), 19, "register writes C0 reg value + 23 clocking bytes");
    assert_eq!(lens.iter().filter(|n| **n == FRAME_LEN).count(), 2);
    assert_eq!(w.frames[0].bytes[..3], [0xC0, 0x13, 0x03]);
    assert_eq!(w.frames[16].bytes[..3], [0x80, 0x20, 0x37]);
    assert_eq!(w.frames[17].bytes[..3], [0xBF, 0x20, 0x16], "per-channel phase stagger, register 0x16");
    assert!(w.frames.iter().all(|f| f.cs_low));
    assert!(w.frames[..21].iter().all(|f| f.released), "every frame but the one in flight is closed by a CS rise");
    assert_eq!(w.ignored_triggers, 0);
}

#[test]
fn three_hundred_ticks_put_three_hundred_frames_on_the_wire_equal_to_the_duty_formula() {
    let Some(mut rig) = Rig::new() else { return };
    let map = offsets(&rig);
    for at in FILTER_STATE {
        rig.m.write_memory(at, &[0u8; ZONES * 2]).unwrap();
    }
    let (mut checked, mut limited, mut free) = (0, 0, 0);
    let mut names = Vec::new();
    for (name, level, avg, peak) in maps() {
        rig.set_level(level);
        rig.set_stats(&avg, &peak);
        names.push(name);
        for _ in 0..50 {
            let (before, want) =
                (rig.frames(), std::mem::replace(&mut rig.next, Expect { level: 0, zones: vec![], budget: 0 }));
            rig.tick();
            assert_eq!(rig.frames(), before + 1, "{name}: one frame per update");
            let frame = rig.wire.borrow().frames.last().unwrap().clone();
            let hit = check_frame(&frame, &want, &map);
            (limited, free) = if hit { (limited + 1, free) } else { (limited, free + 1) };
            checked += 1;
        }
    }
    assert_eq!(checked, 300);
    assert!(limited > 0 && free > 0, "{names:?}: limited {limited}, unlimited {free}");
}

#[test]
fn a_longer_busy_time_changes_no_byte_on_the_wire() {
    let (Some(mut fast), Some(mut slow)) = (Rig::new(), Rig::new()) else { return };
    slow.ldm.borrow_mut().busy_polls = 40;
    for rig in [&mut fast, &mut slow] {
        rig.set_level(65025);
        let (avg, peak) = (vec![180u8; ZONES], vec![255u8; ZONES]);
        rig.set_stats(&avg, &peak);
        for _ in 0..30 {
            rig.tick();
        }
    }
    let (a, b) = (fast.wire.borrow(), slow.wire.borrow());
    assert!(a.frames.len() >= 50 && b.frames.len() >= 30, "{} and {}", a.frames.len(), b.frames.len());
    let tail = |w: &emu_devices::mspi::Wire| {
        w.frames.iter().rev().find(|f| f.bytes.len() == FRAME_LEN).map(|f| f.bytes.clone())
    };
    assert_eq!(tail(&a), tail(&b));
}
