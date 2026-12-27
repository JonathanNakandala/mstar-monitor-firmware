//! A small row-major grid of `i64`, the type of every zone map.

/// A `w` x `h` grid of `i64`, row-major. Indexing is by accessor; out-of-range reads give 0.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Grid {
    w: usize,
    h: usize,
    data: Vec<i64>,
}

impl Grid {
    /// A grid filled with `fill`.
    #[must_use]
    pub fn new(w: usize, h: usize, fill: i64) -> Self {
        Self { w, h, data: vec![fill; w * h] }
    }

    /// A grid from row-major data; `None` when the length is not `w * h`.
    #[must_use]
    pub fn from_vec(w: usize, h: usize, data: Vec<i64>) -> Option<Self> {
        (data.len() == w * h).then_some(Self { w, h, data })
    }

    /// Width in cells.
    #[must_use]
    pub fn width(&self) -> usize {
        self.w
    }

    /// Height in cells.
    #[must_use]
    pub fn height(&self) -> usize {
        self.h
    }

    /// The cells, row-major.
    #[must_use]
    pub fn data(&self) -> &[i64] {
        &self.data
    }

    /// Number of cells.
    #[must_use]
    pub fn len(&self) -> usize {
        self.data.len()
    }

    /// True for a grid with no cells.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.data.is_empty()
    }

    /// The cell at (`x`, `y`), 0 outside the grid.
    #[must_use]
    pub fn at(&self, x: usize, y: usize) -> i64 {
        if x < self.w && y < self.h { self.data.get(y * self.w + x).copied().unwrap_or(0) } else { 0 }
    }

    /// The cell at (`x`, `y`) with the coordinates clamped to the grid (edge replication).
    #[must_use]
    pub fn clamped(&self, x: isize, y: isize) -> i64 {
        let cx = x.clamp(0, self.w as isize - 1) as usize;
        let cy = y.clamp(0, self.h as isize - 1) as usize;
        self.at(cx, cy)
    }

    /// Set the cell at (`x`, `y`); ignored outside the grid.
    pub fn set(&mut self, x: usize, y: usize, v: i64) {
        if x < self.w
            && y < self.h
            && let Some(c) = self.data.get_mut(y * self.w + x)
        {
            *c = v;
        }
    }

    /// A grid of the same shape with `f` applied to every cell.
    #[must_use]
    pub fn map(&self, f: impl Fn(i64) -> i64) -> Self {
        Self { w: self.w, h: self.h, data: self.data.iter().map(|&v| f(v)).collect() }
    }

    /// A grid with `f(self, other)` per cell; both grids must have the same shape (the shorter wins otherwise).
    #[must_use]
    pub fn zip(&self, other: &Self, f: impl Fn(i64, i64) -> i64) -> Self {
        let data: Vec<i64> = self.data.iter().zip(&other.data).map(|(&a, &b)| f(a, b)).collect();
        Self { w: self.w, h: self.h, data }
    }

    /// The sum of all cells.
    #[must_use]
    pub fn sum(&self) -> i64 {
        self.data.iter().sum()
    }

    /// The largest cell (0 for an empty grid).
    #[must_use]
    pub fn max(&self) -> i64 {
        self.data.iter().copied().max().unwrap_or(0)
    }

    /// Build a grid by calling `f(x, y)` for every cell.
    #[must_use]
    pub fn from_fn(w: usize, h: usize, f: impl Fn(usize, usize) -> i64) -> Self {
        let data = (0..h).flat_map(|y| (0..w).map(move |x| (x, y))).map(|(x, y)| f(x, y)).collect();
        Self { w, h, data }
    }
}
