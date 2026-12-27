//! The zone grid of a simulated monitor. The default is the Dell's 24 x 16. Borders
//! are at `i * size / count`, so a count that does not divide the picture gives zones that differ by one pixel.

use crate::params::{SCREEN_H, SCREEN_W, ZONES_X, ZONES_Y};

/// Most zones across.
pub const MAX_COLS: usize = 128;
/// Most zones down.
pub const MAX_ROWS: usize = 72;

/// `cols` x `rows` zones over the panel.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Layout {
    cols: usize,
    rows: usize,
}

impl Default for Layout {
    fn default() -> Self {
        Self::DELL
    }
}

impl Layout {
    /// The UP2718Q's grid.
    pub const DELL: Self = Self { cols: ZONES_X, rows: ZONES_Y };

    /// A grid; `None` outside 1..=`MAX_COLS` by 1..=`MAX_ROWS`.
    #[must_use]
    pub fn new(cols: usize, rows: usize) -> Option<Self> {
        ((1..=MAX_COLS).contains(&cols) && (1..=MAX_ROWS).contains(&rows)).then_some(Self { cols, rows })
    }

    /// `ACROSSxDOWN`, such as `32x18`.
    #[must_use]
    pub fn parse(text: &str) -> Option<Self> {
        let (c, r) = text.split_once(['x', 'X'])?;
        Self::new(c.parse().ok()?, r.parse().ok()?)
    }

    /// Zones across.
    #[must_use]
    pub fn cols(self) -> usize {
        self.cols
    }

    /// Zones down.
    #[must_use]
    pub fn rows(self) -> usize {
        self.rows
    }

    /// All zones.
    #[must_use]
    pub fn zones(self) -> usize {
        self.cols * self.rows
    }

    /// The `cols + 1` vertical borders in panel pixels.
    #[must_use]
    pub fn x_edges(self) -> Vec<usize> {
        (0..=self.cols).map(|i| i * SCREEN_W / self.cols).collect()
    }

    /// The `rows + 1` horizontal borders in panel pixels.
    #[must_use]
    pub fn y_edges(self) -> Vec<usize> {
        (0..=self.rows).map(|i| i * SCREEN_H / self.rows).collect()
    }

    /// Zone size in panel pixels (geometric mean of width and height): the unit of the light-spread sigmas.
    #[must_use]
    pub fn pitch(self) -> f64 {
        ((SCREEN_W as f64 / self.cols as f64) * (SCREEN_H as f64 / self.rows as f64)).sqrt()
    }
}
