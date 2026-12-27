//! The whole chain: statistics to LED duty, one instance per sequence.

use crate::grid::Grid;
use crate::params::{Firmware, Params, Spatial};
use crate::stages::{apply_curve, apply_strength, blend, led_copy, led_duty, spatial_blur, spatial_rings};
use crate::temporal::TemporalFilter;

/// One dimmer: parameters, curve tables and the temporal state.
#[derive(Clone, Debug)]
pub struct Dimmer {
    fw: Firmware,
    p: Params,
    temporal: TemporalFilter,
}

impl Dimmer {
    /// A dimmer at rest.
    #[must_use]
    pub fn new(fw: Firmware, p: Params) -> Self {
        Self { fw, p, temporal: TemporalFilter::new() }
    }

    /// The zone map before the temporal filter, from per-zone average and maximum.
    #[must_use]
    pub fn target(&self, avg: &Grid, peak: &Grid) -> Grid {
        let z = blend(avg, peak, self.p.blend);
        let z = apply_curve(&z, self.fw.input(&self.p.input_curve));
        match self.p.spatial {
            Spatial::Blur => spatial_blur(&z, &self.p.weights),
            Spatial::Rings => spatial_rings(&z, &self.p.weights),
            Spatial::None => z,
        }
    }

    /// Stages after the temporal filter. Returns (duty, status).
    #[must_use]
    pub fn finish(&self, z: &Grid) -> (Grid, i64) {
        let z = apply_strength(z, self.p.strength, self.p.min_clamp);
        let z = apply_curve(&z, self.fw.output(&self.p.output_curve));
        led_duty(&led_copy(&z, self.p.global_strength, self.p.flat), &self.p)
    }

    /// One output frame.
    pub fn frame(&mut self, avg: &Grid, peak: &Grid) -> (Grid, i64) {
        let target = self.target(avg, peak);
        let filtered = self.temporal.step(&target, &self.p);
        self.finish(&filtered)
    }

    /// The result for a still picture: the temporal filter converges exactly to its input.
    #[must_use]
    pub fn steady(&self, avg: &Grid, peak: &Grid) -> (Grid, i64) {
        self.finish(&self.target(avg, peak))
    }
}
