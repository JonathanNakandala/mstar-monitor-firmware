//! One input picture at panel resolution (3840x2160 panel codes), grey or RGB, and the zone statistics taken from it.

use emu_devices::picture_stats;
use fald_core::{Frame, Grid};

/// How a colour pixel is reduced to the one code the zone statistics see. The hardware's rule is not known.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Default)]
pub enum StatSource {
    /// The largest of R, G, B.
    #[default]
    Max,
    /// BT.709 luma of the codes.
    Luma,
}

/// A picture: one plane (grey) or three (R, G, B).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Picture {
    /// The planes, 3840x2160 panel codes each.
    pub planes: Vec<Frame>,
}

impl Picture {
    /// A grey picture.
    #[must_use]
    pub fn grey(frame: Frame) -> Self {
        Self { planes: vec![frame] }
    }

    /// The whole-picture statistics of the scaler: BT.709 luma of the codes (assumed; where the hardware taps the
    /// picture, before or after tone mapping, is not known).
    #[must_use]
    pub fn frame_statistics(&self) -> picture_stats::Frame {
        // Two calls, not one boxed iterator: a call per pixel through a table is what the closed loop spent most time on.
        let count = match self.planes.as_slice() {
            [r, g, b] => tally(r.data().iter().zip(g.data()).zip(b.data()).map(|((&r, &g), &b)| luma(r, g, b))),
            planes => tally(planes.first().map_or(&[][..], Frame::data).iter().copied()),
        };
        let mut out = picture_stats::Frame::default();
        for (bin, codes) in out.histogram.iter_mut().zip(count.chunks(8)) {
            *bin = codes.iter().sum();
        }
        out.pixels = count.iter().sum();
        out.luma_sum = count.iter().zip(0_u64..).map(|(&n, v)| u64::from(n) * v).sum();
        out.min = count.iter().position(|&n| n != 0).map_or(0, |v| v as u8);
        out.max = count.iter().rposition(|&n| n != 0).map_or(0, |v| v as u8);
        out
    }

    /// Per-zone (average, maximum) as the statistics block is assumed to deliver them.
    #[must_use]
    pub fn statistics(&self, source: StatSource) -> (Grid, Grid) {
        let [r, g, b] = self.planes.as_slice() else {
            return self.planes.first().map_or_else(|| Frame::blank(0).block_stats(), Frame::block_stats);
        };
        let codes = r.data().iter().zip(g.data()).zip(b.data()).map(|((&r, &g), &b)| match source {
            StatSource::Max => r.max(g).max(b),
            StatSource::Luma => luma(r, g, b),
        });
        Frame::from_codes(codes.collect()).unwrap_or_else(|| Frame::blank(0)).block_stats()
    }
}

/// How many times each code occurs.
fn tally(codes: impl Iterator<Item = u8>) -> [u32; 256] {
    let mut count = [0_u32; 256];
    codes.for_each(|v| {
        if let Some(n) = count.get_mut(usize::from(v)) {
            *n += 1;
        }
    });
    count
}

fn luma(r: u8, g: u8, b: u8) -> u8 {
    ((54 * u32::from(r) + 183 * u32::from(g) + 19 * u32::from(b) + 128) >> 8) as u8
}
