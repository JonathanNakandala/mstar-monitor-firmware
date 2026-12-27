//! The local-dimming (FALD) simulator core: integer stages, scene generators, block statistics and
//! metrics. No I/O, no dependencies, no unsafe. The reference is the Python model in `simulators/fald_sim`;
//! the golden vectors in `vectors/` come from its `export_fald_vectors.py`.
#![forbid(unsafe_code)]
// Integer to f64 casts here are of small counters and 53-bit draws; the Python model does the same conversions.
#![allow(clippy::cast_precision_loss)]

pub mod dimmer;
pub mod frame;
pub mod grid;
pub mod layout;
pub mod metrics;
pub mod params;
pub mod patterns;
pub mod rng;
pub mod scenarios;
pub mod scene;
pub mod stages;
pub mod temporal;
pub mod video;

pub use dimmer::Dimmer;
pub use frame::{Frame, Stats};
pub use grid::Grid;
pub use layout::Layout;
pub use params::{Curve, Firmware, Params, Spatial};
pub use temporal::TemporalFilter;
