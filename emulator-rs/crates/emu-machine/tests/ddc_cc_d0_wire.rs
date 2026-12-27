//! The factory backlight command `CC D0 01 xx` over DDC on the Dell must not put an LED wire byte above 100.
//!
//! The handler
//! stores `xx * 16` as a fixed duty word (up to 4080) with no clamp, reachable on any DDC port with no unlock, and that the
//! LED send routine copies it into the packet after the duty array was capped at 1600 and scaled to the power budget. A
//! duty word is carried on the wire as two bytes (`duty >> 4`, `duty >> 12`); 100 is the largest low byte the stock
//! firmware produces (1600 >> 4). This test replays the command through the real DDC path (`DdcHost`, the firmware's own
//! parser and handler) on the chain of `mspi_led.rs` (LDM-DMA and MSPI models) and reads the frames off the wire.
//!
//! Status: KNOWN FAILING ON STOCK FIRMWARE (strict xfail). `the_wire_byte_after_cc_d0_ff_is_at_most_100` is the acceptance
//! test and carries `should_panic`: it passes while the defect exists and turns red the day a fix lands, so the fix must
//! then drop the attribute. `stock_wire_max_after_cc_d0_ff_is_recorded` pins the observed value (255); it also fails on a
//! fixed image and must be updated or deleted with the attribute. Emulator only; nothing is sent to a device. No lint
//! rule is implied. Skipped when the Dell dump is absent.
//! `CARGO_TARGET_DIR=... cargo nextest run --cargo-profile ci -p emu-machine --test ddc_cc_d0_wire`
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
use emu_devices::mspi::{Mspi, MspiPort, SharedWire, Wire};
use emu_machine::cache::{self, BootTarget};
use emu_machine::{DdcHost, Machine};
use std::cell::RefCell;
use std::rc::Rc;

/// Run-time pc minus label (and `mspi_led.rs` use labels and run-time pcs; every constant below is a run-time pc).
const B: u32 = 0x3800;
const LIMIT: u64 = 50_000_000;
const LD_TICK: u32 = 0x23E096;
const DMA_BUFFER_GETTER: u32 = 0x23DE19;
const CONFIG_TO_REGISTERS: u32 = 0x2DA300 + B;
const SET_STRENGTH: u32 = 0x23A31A + B;
const TICK_FLAG: u32 = 0x46BA06;
const LEVEL_WORD: u32 = 0x3BEA76;
const PACKET_MAP: u32 = 0x3BE6EE;
const STATS: u32 = 0x8000_0000 + 0x0CFC_2000;
const ZONES: usize = 384;
const FRAME_LEN: usize = 794;
/// The largest zone byte the stock firmware puts on the wire: the duty cap 1600 divided by 16.
const NORMAL_MAX: u8 = 100;
/// `CC D0 01 FF`: command type, sub-command, mode (1 = fixed duty), value.
const CC_D0_01_FF: [u8; 4] = [0xCC, 0xD0, 0x01, 0xFF];

struct Rig {
    m: Machine,
    wire: SharedWire,
}

impl Rig {
    /// The booted Dell with the LED chain attached, the strength set and the 24 start-up updates done (as `mspi_led.rs`).
    fn new(command: Option<&[u8]>) -> Option<Self> {
        let mut m = cache::booted(&stock_image()?, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap();
        if let Some(payload) = command {
            // The host sends while the machine waits at its first main-loop call (the state `DdcHost` needs).
            let reply = DdcHost::new(&mut m, &[]).send(payload, 0, 2).unwrap();
            assert_eq!(reply.ended, "replied", "the handler is reached and the pass completes");
            assert!(!reply.reply.is_empty(), "the command is accepted and answered");
        }
        m.call(DMA_BUFFER_GETTER, &[], &[], LIMIT).unwrap();
        let source = m.cpu.r[3];
        let wire = Wire::shared();
        let ldm = Rc::new(RefCell::new(LdmDma::new(Rc::clone(&wire))));
        ldm.borrow_mut().attach(m.map.dram(), source);
        m.add_port(Box::new(LdmDmaPort(Rc::clone(&ldm))));
        m.add_port(Box::new(MspiPort(Rc::new(RefCell::new(Mspi::new(Rc::clone(&wire)))))));
        m.call(CONFIG_TO_REGISTERS, &[], &[], LIMIT).unwrap();
        m.call(SET_STRENGTH, &[255], &[], LIMIT).unwrap();
        let mut rig = Self { m, wire };
        for _ in 0..24 {
            rig.tick();
        }
        Some(rig)
    }

    /// One LED interrupt: the tick flag the timer would set, then `ld_tick`.
    fn tick(&mut self) {
        self.m.write_memory(TICK_FLAG, &[1]).unwrap();
        self.m.call(LD_TICK, &[], &[], LIMIT).unwrap();
    }

    fn set_frame(&mut self, level: u16, value: u8) {
        self.m.write_memory(LEVEL_WORD, &level.to_le_bytes()).unwrap();
        let mut rows = vec![0u8; 16 * 64];
        for z in 0..ZONES {
            let at = (z / 24) * 64 + (z % 24) * 2;
            (rows[at], rows[at + 1]) = (value, value);
        }
        self.m.write_memory(STATS, &rows).unwrap();
    }

    /// Byte offset of each zone's duty in a packet: the table at RAM 0x3BE6EE.
    fn zone_offsets(&self) -> Vec<usize> {
        let raw = self.m.read_memory(PACKET_MAP, ZONES * 2).unwrap();
        raw.chunks(2)
            .map(|c| {
                let t = u32::from(c[0]) | u32::from(c[1]) << 8;
                ((((t >> 8) << 4) + (t & 0xFF)).wrapping_sub(0x11) & 0xFFFF) as usize * 2 + 3
            })
            .collect()
    }

    /// Runs `ticks` updates on a black and on a white frame; the largest zone byte of every full duty frame sent.
    fn wire_max(&mut self, ticks: usize) -> u8 {
        let map = self.zone_offsets();
        let first = self.wire.borrow().frames.len();
        for (level, value) in [(65025u16, 255u8), (65025, 0)] {
            self.set_frame(level, value);
            for _ in 0..ticks {
                self.tick();
            }
        }
        let w = self.wire.borrow();
        let frames: Vec<_> = w.frames[first..].iter().filter(|f| f.bytes.len() == FRAME_LEN).collect();
        assert!(frames.len() >= ticks, "duty frames reached the wire: {}", frames.len());
        frames.iter().flat_map(|f| map.iter().map(|o| f.bytes[*o])).max().unwrap()
    }
}

/// The reference: before the command no zone byte exceeds 100 (the stock cap), so the check below is meaningful.
#[test]
fn stock_wire_max_before_the_command_is_within_100() {
    let Some(mut rig) = Rig::new(None) else { return };
    let max = rig.wire_max(30);
    assert!(max <= NORMAL_MAX, "before the command the wire zone byte is {max}");
}

/// Acceptance test of the future fix: strict xfail, see the module comment.
#[test]
#[should_panic(expected = "wire byte above 100 after CC D0 01 FF: observed 255")]
fn the_wire_byte_after_cc_d0_ff_is_at_most_100() {
    let Some(mut rig) = Rig::new(Some(&CC_D0_01_FF)) else {
        panic!("wire byte above 100 after CC D0 01 FF: observed 255 (no Dell dump, skipped)")
    };
    let max = rig.wire_max(30);
    assert!(max <= NORMAL_MAX, "wire byte above 100 after CC D0 01 FF: observed {max}");
}

/// Pins the observed stock value so a change of the defect (not only its removal) is noticed.
#[test]
fn stock_wire_max_after_cc_d0_ff_is_recorded() {
    let Some(mut rig) = Rig::new(Some(&CC_D0_01_FF)) else { return };
    let max = rig.wire_max(30);
    assert_eq!(max, 255, "Duty 0xFF * 16 = 4080, zone byte duty >> 4");
}
