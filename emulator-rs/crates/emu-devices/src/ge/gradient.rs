//! Colour gradients of the 2D engine: a start colour and a slope per channel across and down, as the registers hold them,
//! and the slopes the Dell driver computes from two colours. Both the engine model and the renderer of the draw log use it.
//!
//! Approximate [I]. The register layout and the slopes follow the driver's own arithmetic. Not known: how the engine
//! rounds, the pattern of its dithering (the driver switches dithering on for a gradient; the model does not dither), and
//! whether the colours start at the corner of the rectangle or at the edge of the clip window (the model: the corner).

use super::Regs;

/// Text for every output that holds a gradient.
pub const APPROXIMATE: &str = "approximate: rounding, dithering and clipped edges of the chip are not known";

/// Fraction bits of a colour slope.
const FRACTION: u32 = 12;
/// Command bits: slopes across, slopes down.
const ACROSS: u32 = 0x1000;
const DOWN: u32 = 0x2000;

/// The direction of a gradient, with the numbers the firmware's draw records use.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Direction {
    /// Left to right (style 2).
    Across,
    /// Top to bottom (style 4).
    Down,
    /// Both (style 0x64).
    Diagonal,
    /// There and back, left to right in two halves (style 0x16).
    AcrossAndBack,
    /// There and back, top to bottom in two halves (style 0x32).
    DownAndBack,
}

impl Direction {
    /// The direction of a style number; `None` for a plain fill (every other number).
    #[must_use]
    pub fn of_style(style: u32) -> Option<Self> {
        Some(match style {
            2 => Self::Across,
            4 => Self::Down,
            0x64 => Self::Diagonal,
            0x16 => Self::AcrossAndBack,
            0x32 => Self::DownAndBack,
            _ => return None,
        })
    }
}

/// True if a command with this command register is a fill with slopes.
#[must_use]
pub fn is_gradient(command: u32) -> bool {
    command >> 4 & 7 == 3 && command & (ACROSS | DOWN) != 0
}

/// One colour channel: its start value and its slopes.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
struct Channel {
    start: i32,
    across: i32,
    down: i32,
}

/// A start colour and its slopes, channels in the order blue, green, red, alpha.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Ramp([Channel; 4]);

/// The driver's slope over `side` pixels: truncated towards zero, `side - 1` steps.
fn slope(from: i32, to: i32, side: i32) -> i32 {
    if side > 1 { ((to - from) << FRACTION) / (side - 1) } else { 0 }
}

impl Ramp {
    /// The gradient of a fill command.
    #[must_use]
    pub fn of(regs: &Regs) -> Self {
        // Colours: 20 bits signed in a register pair. Alpha: one register, 11 fraction bits.
        let colour = |n: usize| (regs.pair(n) as i32) << 12 >> 12;
        let alpha = |n: usize| regs.s(n) << 1;
        let on = |bit: u32, slope: i32| if regs.r(0x60) & bit != 0 { slope } else { 0 };
        let [blue, green, red, opacity] = regs.pair(0x70).to_le_bytes().map(i32::from);
        let channel = |start, across, down| Channel { start, across: on(ACROSS, across), down: on(DOWN, down) };
        Self([
            channel(blue, colour(0x7A), colour(0x7C)),
            channel(green, colour(0x76), colour(0x78)),
            channel(red, colour(0x72), colour(0x74)),
            channel(opacity, alpha(0x7E), alpha(0x7F)),
        ])
    }

    /// What the driver sets up for a `w` x `h` rectangle that goes across, down or both. The two directions that come back
    /// are two rectangles: see [`halves`].
    #[must_use]
    pub fn between(from: u32, to: u32, (w, h): (i32, i32), direction: Direction) -> Self {
        // A diagonal reaches a middle colour at the right edge: each side gets its share by the square of its length.
        let (ww, hh) = (i64::from(w) * i64::from(w), i64::from(h) * i64::from(h));
        let channel = |start: u8, end: u8| {
            let (start, end) = (i32::from(start), i32::from(end));
            let middle = match direction {
                Direction::Across | Direction::AcrossAndBack => end,
                Direction::Down | Direction::DownAndBack => start,
                Direction::Diagonal => start + (i64::from(end - start) * ww / (ww + hh).max(1)) as i32,
            };
            Channel { start, across: slope(start, middle, w), down: slope(middle, end, h) }
        };
        let ([b0, g0, r0, a0], [b1, g1, r1, a1]) = (from.to_le_bytes(), to.to_le_bytes());
        Self([channel(b0, b1), channel(g0, g1), channel(r0, r1), channel(a0, a1)])
    }

    /// The ARGB colour `dx`, `dy` pixels from the corner.
    #[must_use]
    pub fn at(&self, dx: i32, dy: i32) -> u32 {
        u32::from_le_bytes(self.0.map(|c| {
            let moved = i64::from(c.across) * i64::from(dx) + i64::from(c.down) * i64::from(dy);
            (i64::from(c.start) + (moved >> FRACTION)).clamp(0, 255) as u8
        }))
    }
}

/// A rectangle (x, y, w, h).
pub type Rect = (i32, i32, i32, i32);

/// The rectangles (x, y, w, h) the driver fills for a direction, each with its two colours. A direction that comes back is
/// two halves; the last column or row of an odd side stays as it was.
#[must_use]
pub fn halves(rect: Rect, from: u32, to: u32, direction: Direction) -> Vec<(Rect, u32, u32)> {
    let (x, y, w, h) = rect;
    match direction {
        Direction::AcrossAndBack => {
            let half = w >> 1;
            vec![((x, y, half, h), from, to), ((x + half, y, half, h), to, from)]
        }
        Direction::DownAndBack => {
            let half = h >> 1;
            vec![((x, y, w, half), from, to), ((x, y + half, w, half), to, from)]
        }
        _ => vec![(rect, from, to)],
    }
}
