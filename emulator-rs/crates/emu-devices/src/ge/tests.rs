//! Synthetic commands: small buffers in an empty DRAM, registers stored as the firmware stores them.

use super::gradient::{Direction, Ramp, halves};
use super::{Ge, State};
use emu_bus::{MmioPort, Ram, Region, SharedRam};
use emu_core::{EmuResult, Width};
use std::cell::RefCell;
use std::rc::Rc;

const DST: u32 = 0x1000;
const SRC: u32 = 0x8000;

struct Rig {
    ge: Ge,
    dram: SharedRam,
    state: Rc<RefCell<State>>,
}

impl Rig {
    /// An 8 x 4 ARGB1555 destination cleared to 0, clip to the buffer.
    fn new() -> Self {
        let dram = SharedRam::new(Ram::new(0x1_0000, 0));
        let state = Rc::new(RefCell::new(State::default()));
        let ge = Ge::new(dram.clone(), Rc::clone(&state));
        let mut rig = Self { ge, dram, state };
        // Output alpha: the constant of register 0x13.
        rig.set(&[(0x00, 1), (0x13, 0xFF), (0x26, DST), (0x33, 16), (0x34, 0x0C09), (0x56, 7), (0x58, 3)]);
        rig
    }

    fn set(&mut self, regs: &[(u32, u32)]) {
        for &(n, v) in regs {
            self.ge.write(super::BASE + 4 * n, 2, v).unwrap();
        }
    }

    fn pixel(&self, x: u32, y: u32) -> u32 {
        self.dram.with(|r| r.read(DST + 16 * y + 2 * x, Width::Half)).unwrap()
    }

    fn poke(&self, at: u32, width: Width, v: u32) -> EmuResult<()> {
        self.dram.with(|r| r.write(at, width, v))
    }

    fn row(&self, y: u32) -> Vec<u32> {
        (0..8).map(|x| self.pixel(x, y)).collect()
    }

    fn skipped(&self) -> Option<&'static str> {
        self.state.borrow().commands.last().and_then(|c| c.skipped)
    }
}

#[test]
fn the_status_word_is_idle_and_other_registers_latch() {
    let mut rig = Rig::new();
    assert_eq!(rig.ge.read(super::BASE + 0x1C, 2).unwrap(), 0xF880);
    assert_eq!(rig.ge.read(super::BASE + 4 * 0x33, 2).unwrap(), 16);
}

#[test]
fn a_fill_covers_the_inclusive_rectangle_inside_the_clip_window() {
    let mut rig = Rig::new();
    // ARGB ff333333, corners (1,1) and (9,2): the clip stops it at x = 7.
    rig.set(&[(0x70, 0x3333), (0x71, 0xFF33), (0x68, 1), (0x69, 1), (0x6A, 9), (0x6B, 2), (0x60, 0x30)]);
    assert_eq!(rig.skipped(), None);
    assert_eq!(rig.row(0), [0; 8]);
    assert_eq!(rig.row(1), [0, 0x98C6, 0x98C6, 0x98C6, 0x98C6, 0x98C6, 0x98C6, 0x98C6]);
    assert_eq!(rig.row(3), [0; 8]);
    assert_eq!(rig.state.borrow().buffers[&DST].width(), 8);
    assert_eq!(rig.state.borrow().buffers[&DST].height, 3);
}

#[test]
fn a_keyed_copy_leaves_the_key_colour_out() {
    let mut rig = Rig::new();
    for (x, v) in [0x8001, 0xFC1F, 0x8003].into_iter().enumerate() {
        rig.poke(SRC + 2 * x as u32, Width::Half, v).unwrap();
    }
    // Source colour key magenta (ff, 00, ff), 3 x 1 from the source origin to (2, 0).
    rig.set(&[(0x00, 0x41), (0x14, 0x00FF), (0x15, 0x00FF), (0x16, 0x00FF), (0x17, 0x00FF)]);
    rig.set(&[(0x20, SRC), (0x30, 6), (0x6E, 3), (0x6F, 1), (0x68, 2), (0x6A, 4), (0x60, 0x40)]);
    assert_eq!(rig.row(0), [0, 0, 0x8001, 0, 0x8003, 0, 0, 0]);
}

#[test]
fn a_two_bit_glyph_blends_with_the_colour_registers() {
    let mut rig = Rig::new();
    // Pixels 0, 1, 2, 3 (first pixel in the high bits): transparent by key, then alpha 0x55, 0xaa, 0xff of white.
    rig.poke(SRC, Width::Byte, 0b0001_1011).unwrap();
    rig.set(&[(0x00, 0x45), (0x11, 2), (0x12, 0x200), (0x13, 0xFF)]);
    rig.set(&[(0x14, 0x101), (0x15, 0x101), (0x16, 0x101), (0x17, 0x101), (0x35, 0x101), (0x36, 0xFF01)]);
    rig.set(&[(0x37, 0xFFFF), (0x38, 0x55FF), (0x39, 0xFFFF), (0x3A, 0xAAFF), (0x3B, 0xFFFF), (0x3C, 0xFFFF)]);
    rig.set(&[(0x34, 0x0C01), (0x20, SRC), (0x30, 1), (0x6E, 4), (0x6F, 1), (0x6A, 3), (0x60, 0x40)]);
    // Over black: a third, two thirds and all of white, in 5 bits; the destination's alpha bit (0) stays.
    assert_eq!(rig.row(0)[..4], [0, 0x294A, 0x56B5, 0x7FFF]);
}

#[test]
fn a_stretched_copy_takes_the_nearest_pixel_when_the_command_asks() {
    let mut rig = Rig::new();
    rig.poke(SRC, Width::Half, 0x8001).unwrap();
    rig.poke(SRC + 2, Width::Half, 0x8002).unwrap();
    // Half a source pixel per step, phase -0.25 (0x1c00 in s1.12), nearest (command bit 14).
    rig.set(&[(0x01, 0x10), (0x20, SRC), (0x30, 4), (0x6E, 2), (0x6F, 1), (0x64, 0x800), (0x65, 0x1000)]);
    rig.set(&[(0x5E, 0x1C00), (0x6A, 3), (0x60, 0x4040)]);
    assert_eq!(rig.row(0)[..4], [0x8001, 0x8001, 0x8002, 0x8002]);
}

#[test]
fn what_is_not_modelled_draws_nothing_and_says_so() {
    let mut rig = Rig::new();
    rig.set(&[(0x6A, 7), (0x6B, 3), (0x60, 0x10)]);
    assert_eq!(rig.skipped(), Some("primitive"));
    rig.set(&[(0x00, 0x21), (0x60, 0x30)]);
    assert_eq!(rig.skipped(), Some("ROP2"));
    rig.set(&[(0x00, 1), (0x26, 0xFFF0), (0x27, 0xFFFF), (0x70, 1), (0x60, 0x30)]);
    assert_eq!(rig.skipped(), Some("outside DRAM"));
    assert_eq!(rig.row(0), [0; 8]);
}

/// Stores the slopes of `ramp` as the driver would: pairs of 20 bits, alpha in 16 bits with 11 fraction bits.
fn slope_regs(first: u32, slopes: [i32; 3]) -> Vec<(u32, u32)> {
    let parts = |(k, v): (u32, i32)| {
        let v = v as u32 & 0xF_FFFF;
        [(first + 4 * k, v & 0xFFFF), (first + 4 * k + 1, v >> 16)]
    };
    (0..3).zip(slopes).flat_map(parts).collect()
}

#[test]
fn a_gradient_steps_across_from_the_start_colour_in_both_directions() {
    let mut rig = Rig::new();
    // Red rises 0 to 255 over 8 pixels, green falls by 16 a pixel from 0x80, blue stays 0.
    rig.set(&[(0x70, 0x8000), (0x71, 0xFF00)]);
    rig.set(&slope_regs(0x72, [255 * 4096 / 7, -16 * 4096, 0]));
    rig.set(&[(0x6A, 7), (0x6B, 3), (0x60, 0x1030)]);
    assert_eq!(rig.skipped(), None);
    // 5 bits of 0, 36, 72, 109, 145, 182, 218, 254 and of 128, 112, ... 16; the alpha bit set.
    let want: Vec<u32> = [(0, 16), (4, 14), (9, 12), (13, 10), (18, 8), (22, 6), (27, 4), (31, 2)]
        .map(|(r, g)| 0x8000 | r << 10 | g << 5)
        .into();
    assert_eq!(rig.row(0), want);
    assert_eq!(rig.row(3), want);
}

#[test]
fn only_the_axis_the_command_names_is_used() {
    let mut rig = Rig::new();
    // Slopes left over from another command: across 32 a pixel in red, down 64 a row in green and -8 in blue.
    rig.set(&slope_regs(0x72, [32 * 4096, 0, 0]));
    rig.set(&slope_regs(0x74, [0, 64 * 4096, -8 * 4096]));
    rig.set(&[(0x70, 0x0020), (0x71, 0xFF00), (0x6A, 7), (0x6B, 3), (0x60, 0x2030)]);
    assert_eq!((rig.row(0), rig.row(3)), (vec![0x8004; 8], vec![0x8000 | 24 << 5 | 1; 8]));
    rig.set(&[(0x60, 0x3030)]);
    assert_eq!((rig.pixel(0, 0), rig.pixel(7, 3)), (0x8004, 0x8000 | 28 << 10 | 24 << 5 | 1));
    rig.set(&[(0x60, 0x30)]);
    assert_eq!(rig.row(3), [0x8004; 8]);
}

#[test]
fn colours_of_a_gradient_stop_at_0_and_255_and_start_at_the_corner_not_at_the_clip() {
    let mut rig = Rig::new();
    rig.set(&slope_regs(0x72, [100 * 4096, -100 * 4096, 0]));
    rig.set(&[(0x70, 0xFF00), (0x71, 0xFF00), (0x55, 1), (0x6A, 7), (0x60, 0x1030)]);
    let row = rig.row(0);
    assert_eq!(row[..3], [0, 0x8000 | 12 << 10 | 19 << 5, 0x8000 | 25 << 10 | 6 << 5]);
    assert_eq!(row[3..], [0xFC00; 5]);
}

#[test]
fn the_alpha_slope_has_eleven_fraction_bits() {
    let mut rig = Rig::new();
    // Output alpha from the source (register 0x12), from 0xbf down by 16 a pixel: the alpha bit drops below 128.
    rig.set(&slope_regs(0x72, [0; 3]));
    rig.set(&[(0x12, 0x100), (0x7E, 0x1_0000 - 16 * 2048), (0x70, 0), (0x71, 0xBF00), (0x6A, 7), (0x60, 0x1030)]);
    assert_eq!(rig.row(0), [0x8000, 0x8000, 0x8000, 0x8000, 0, 0, 0, 0]);
}

#[test]
fn gradients_are_counted_and_named_approximate_and_a_palette_buffer_gets_none() {
    let mut rig = Rig::new();
    rig.set(&[(0x6A, 7), (0x60, 0x30), (0x60, 0x1030), (0x60, 0x2030)]);
    {
        let mut state = rig.state.borrow_mut();
        assert_eq!(state.summary()[&(3, 9, 12, "gradient, approximate")], (2, 16));
        assert_eq!(state.summary()[&(3, 9, 12, "drawn")], (1, 8));
        state.commands.clear();
        assert_eq!(state.gradients, 2, "the count outlives the log");
    }
    rig.set(&[(0x34, 0x0404), (0x60, 0x1030)]);
    assert_eq!(rig.skipped(), Some("gradient to I8"));
    assert_eq!(rig.state.borrow().gradients, 2);
}

#[test]
fn the_slopes_are_those_of_the_driver() {
    // Registers the emulated driver wrote for 640 x 96 pixels from 102040 to 60c0f0: across, then both ways.
    let (from, to) = (0xFF10_2040, 0xFF60_C0F0);
    let mut regs = super::Regs([0; 128]);
    (regs.0[0x60], regs.0[0x70], regs.0[0x71]) = (0x1030, 0x2040, 0xFF10);
    (regs.0[0x72], regs.0[0x76], regs.0[0x7A]) = (0x200, 0x401, 0x468);
    assert_eq!(Ramp::between(from, to, (640, 96), Direction::Across), Ramp::of(&regs));
    regs.0[0x60] = 0x3030;
    (regs.0[0x72], regs.0[0x76], regs.0[0x7A]) = (0x1F3, 0x3E7, 0x44E);
    (regs.0[0x74], regs.0[0x78], regs.0[0x7C]) = (0x56, 0xAC, 0xAC);
    assert_eq!(Ramp::between(from, to, (640, 96), Direction::Diagonal), Ramp::of(&regs));
    // One pixel wide: no slope, the start colour.
    let thin = Ramp::between(0xFF10_2030, 0xFFFF_FFFF, (1, 9), Direction::Across);
    assert_eq!(thin.at(0, 8), 0xFF10_2030);
}

#[test]
fn a_direction_that_comes_back_is_two_halves() {
    let (a, b) = (1, 2);
    assert_eq!(halves((10, 20, 7, 4), a, b, Direction::Across), [((10, 20, 7, 4), a, b)]);
    assert_eq!(
        halves((10, 20, 7, 4), a, b, Direction::AcrossAndBack),
        [((10, 20, 3, 4), a, b), ((13, 20, 3, 4), b, a)]
    );
    assert_eq!(halves((0, 0, 7, 5), a, b, Direction::DownAndBack), [((0, 0, 7, 2), a, b), ((0, 2, 7, 2), b, a)]);
    assert_eq!(
        [1, 2, 4, 0x64, 0x16, 0x32, 0x10].map(|s| Direction::of_style(s).is_some()),
        [false, true, true, true, true, true, false]
    );
}
