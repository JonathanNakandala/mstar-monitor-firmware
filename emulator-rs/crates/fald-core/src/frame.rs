//! A 3840x2160 8-bit panel-code picture and the block statistics taken from it.

use crate::grid::Grid;
use crate::layout::Layout;
use crate::params::{SCREEN_H, SCREEN_W, ZONE_H, ZONE_W, ZONES_X, ZONES_Y};

/// A panel-code picture (grey, 8 bit), row-major, `SCREEN_W` x `SCREEN_H`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Frame {
    data: Vec<u8>,
}

fn clip(v: i64, max: usize) -> usize {
    usize::try_from(v.max(0)).unwrap_or(0).min(max)
}

impl Frame {
    /// A frame filled with `level`.
    #[must_use]
    pub fn blank(level: u8) -> Self {
        Self { data: vec![level; SCREEN_W * SCREEN_H] }
    }

    /// A frame from row-major codes; `None` unless there are exactly `SCREEN_W * SCREEN_H`.
    #[must_use]
    pub fn from_codes(data: Vec<u8>) -> Option<Self> {
        (data.len() == SCREEN_W * SCREEN_H).then_some(Self { data })
    }

    /// The pixels, row-major.
    #[must_use]
    pub fn data(&self) -> &[u8] {
        &self.data
    }

    /// Fill rows `y0..y1` and columns `x0..x1` (half open, clipped to the panel) with `v`.
    pub fn fill(&mut self, x0: i64, x1: i64, y0: i64, y1: i64, v: u8) {
        let (xa, xb) = (clip(x0, SCREEN_W), clip(x1, SCREEN_W));
        for row in self.data.chunks_mut(SCREEN_W).take(clip(y1, SCREEN_H)).skip(clip(y0, SCREEN_H)) {
            if let Some(span) = row.get_mut(xa..xb.max(xa)) {
                span.fill(v);
            }
        }
    }

    /// `patterns.box`: a `w` x `h` rectangle centred on (`cx`, `cy`) on a `back` background.
    #[must_use]
    pub fn boxed(cx: i64, cy: i64, w: i64, h: i64, value: u8, back: u8) -> Self {
        let mut f = Self::blank(back);
        f.fill(cx - w / 2, cx + (w + 1) / 2, cy - h / 2, cy + (h + 1) / 2, value);
        f
    }

    /// `video._rect`: the rectangle at (`x`, `y`) of size `w` x `h`.
    pub fn rect(&mut self, left: i64, top: i64, width: i64, height: i64, value: u8) {
        self.fill(left, left + width, top, top + height, value);
    }

    /// Every pixel times `k`, truncated (`(base * float(k)).astype(uint8)`).
    #[must_use]
    pub fn scaled(&self, k: f64) -> Self {
        Self { data: self.data.iter().map(|&v| (f64::from(v) * k) as u8).collect() }
    }

    /// Set every pixel where `mask` is non-zero to `value`.
    pub fn overlay(&mut self, mask: &Self, value: u8) {
        for (px, &m) in self.data.iter_mut().zip(&mask.data) {
            if m > 0 {
                *px = value;
            }
        }
    }

    /// Statistics on a grid of `ZONES_X*sub_x` by `ZONES_Y*sub_y` blocks: (sum, max) per block.
    fn blocks(&self, sub_x: usize, sub_y: usize) -> (Grid, Grid) {
        let (bw, bh) = (ZONE_W / sub_x, ZONE_H / sub_y);
        let (gw, gh) = (ZONES_X * sub_x, ZONES_Y * sub_y);
        let mut total = Grid::new(gw, gh, 0);
        let mut peak = Grid::new(gw, gh, 0);
        for (y, row) in self.data.chunks(SCREEN_W).enumerate() {
            for (bx, span) in row.chunks_exact(bw).enumerate() {
                let sum: i64 = span.iter().map(|&v| i64::from(v)).sum();
                let top = span.iter().copied().max().map_or(0, i64::from);
                let by = y / bh;
                total.set(bx, by, total.at(bx, by) + sum);
                peak.set(bx, by, peak.at(bx, by).max(top));
            }
        }
        (total, peak)
    }

    /// `algorithm.block_stats`: per-zone (average truncated, maximum).
    #[must_use]
    pub fn block_stats(&self) -> (Grid, Grid) {
        let (total, peak) = self.blocks(1, 1);
        ((total.map(|t| t / (ZONE_W * ZONE_H) as i64)), peak)
    }

    /// `block_stats` on any grid: each zone's average is over its own pixel count.
    #[must_use]
    pub fn block_stats_on(&self, layout: Layout) -> (Grid, Grid) {
        if layout == Layout::DELL {
            return self.block_stats();
        }
        let (xs, ys) = (layout.x_edges(), layout.y_edges());
        let (cols, rows) = (layout.cols(), layout.rows());
        let (mut total, mut peak) = (vec![0_i64; cols * rows], vec![0_i64; cols * rows]);
        let mut zy = 0;
        for (y, row) in self.data.chunks(SCREEN_W).enumerate() {
            if ys.get(zy + 1).is_some_and(|&edge| y >= edge) {
                zy += 1;
            }
            let start = (zy * cols).min(total.len());
            let sums = total.get_mut(start..).unwrap_or_default();
            let tops = peak.get_mut(start..).unwrap_or_default();
            for ((t, p), edge) in sums.iter_mut().zip(tops).zip(xs.windows(2)) {
                let span = edge.first().zip(edge.last()).and_then(|(&a, &b)| row.get(a..b)).unwrap_or_default();
                *t += span.iter().map(|&v| i64::from(v)).sum::<i64>();
                *p = (*p).max(span.iter().copied().max().map_or(0, i64::from));
            }
        }
        let width = |e: &[usize], i: usize| e.get(i + 1).copied().unwrap_or(0) - e.get(i).copied().unwrap_or(0);
        let avg = Grid::from_fn(cols, rows, |x, y| {
            total.get(y * cols + x).copied().unwrap_or(0) / ((width(&xs, x) * width(&ys, y)).max(1) as i64)
        });
        (avg, Grid::from_fn(cols, rows, |x, y| peak.get(y * cols + x).copied().unwrap_or(0)))
    }

    /// `scenarios.Stats` / `video.VFrame`: zone statistics plus the finer grid.
    #[must_use]
    pub fn stats(&self, sub_x: usize, sub_y: usize) -> Stats {
        let (total, sub_max) = self.blocks(sub_x, sub_y);
        let area = ((ZONE_W / sub_x) * (ZONE_H / sub_y)) as i64;
        let sub_avg = total.map(|t| t / area);
        let zone_sum = |g: &Grid, f: fn(i64, i64) -> i64| {
            Grid::from_fn(ZONES_X, ZONES_Y, |x, y| {
                let mut acc = 0;
                for sy in 0..sub_y {
                    for sx in 0..sub_x {
                        acc = f(acc, g.at(x * sub_x + sx, y * sub_y + sy));
                    }
                }
                acc
            })
        };
        let avg = zone_sum(&total, |a, b| a + b).map(|t| t / (area * (sub_x * sub_y) as i64));
        let max = zone_sum(&sub_max, i64::max);
        Stats { avg, max, sub_avg, sub_max }
    }

    /// An order-sensitive checksum of the pixels: `(sum, sum of v * ((i * 2654435761) mod 2^32) mod 2^64)`.
    #[must_use]
    pub fn checksum(&self) -> (u64, u64) {
        let mut s1 = 0_u64;
        let mut s2 = 0_u64;
        for (i, &v) in self.data.iter().enumerate() {
            let v = u64::from(v);
            s1 += v;
            s2 = s2.wrapping_add(v.wrapping_mul((i as u64).wrapping_mul(2_654_435_761) & 0xFFFF_FFFF));
        }
        (s1, s2)
    }
}

/// Zone and sub-zone statistics of one frame.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Stats {
    /// Per-zone average.
    pub avg: Grid,
    /// Per-zone maximum.
    pub max: Grid,
    /// Average per finer block.
    pub sub_avg: Grid,
    /// Maximum per finer block.
    pub sub_max: Grid,
}
