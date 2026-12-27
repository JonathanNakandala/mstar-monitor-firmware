//! A scene: a frame generator and the probe rectangles of uniform content, one call per frame index.

use crate::frame::Frame;

/// A rectangle of uniform content (`box` is `(x0, y0, x1, y1)` in panel pixels).
#[derive(Clone, Debug, PartialEq)]
pub struct Probe {
    /// Name ("spot", "object", "trail", "field", ...).
    pub name: String,
    /// `(x0, y0, x1, y1)`.
    pub rect: (i64, i64, i64, i64),
    /// The code shown there.
    pub code: f64,
}

impl Probe {
    /// A probe from borrowed parts.
    #[must_use]
    pub fn new(name: &str, rect: (i64, i64, i64, i64), code: f64) -> Self {
        Self { name: name.to_string(), rect, code }
    }

    /// `scenarios._around`: a square of `size` centred on (`cx`, `cy`).
    #[must_use]
    pub fn around(name: &str, cx: i64, cy: i64, size: i64, code: f64) -> Self {
        Self::new(name, (cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2), code)
    }
}

/// Frame generator type.
pub type FrameFn = Box<dyn Fn(usize) -> Frame>;
/// Probe generator type.
pub type ProbeFn = Box<dyn Fn(usize) -> Vec<Probe>>;

/// A scene of `len` frames. `lead_in` copies of the first frame are shown first (not scored).
pub struct Scene {
    /// Number of frames.
    pub len: usize,
    /// Lead-in frames.
    pub lead_in: usize,
    frame: FrameFn,
    probes: ProbeFn,
}

impl Scene {
    /// Build a scene from its generators.
    #[must_use]
    pub fn new(len: usize, lead_in: usize, frame: FrameFn, probes: ProbeFn) -> Self {
        Self { len, lead_in, frame, probes }
    }

    /// A scene with no probes.
    #[must_use]
    pub fn bare(len: usize, frame: FrameFn) -> Self {
        Self::new(len, 0, frame, Box::new(|_| Vec::new()))
    }

    /// The picture of frame `i`.
    #[must_use]
    pub fn frame(&self, i: usize) -> Frame {
        (self.frame)(i)
    }

    /// The probes of frame `i`.
    #[must_use]
    pub fn probes(&self, i: usize) -> Vec<Probe> {
        (self.probes)(i)
    }
}
