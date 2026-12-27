//! The FALD simulator's optics side: light spread, LCD transmission, luminance metrics, and own PNG, GIF and
//! HTML output. The reference emulator is `simulators/fald_sim` (`optics.py`, `metrics.py`, `video.py`); golden vectors in
//! `vectors/` come from `simulators/fald_sim/export_fald_optics.py`. The monitors' values come from the Python simulator's
//! profile files (`profile`), read with `serde_json`, the only outside package. No unsafe.
#![forbid(unsafe_code)]
// Pixel loops over fixed-size buffers: slicing is by construction; casts are of small counters.
#![allow(clippy::indexing_slicing, clippy::cast_precision_loss)]

pub mod cli;
pub mod deflate;
pub mod drivers;
pub mod firmware;
pub mod gif;
pub mod html;
pub mod lum;
pub mod optics;
pub mod png;
pub mod profile;
pub mod run;
pub mod vframe;
pub mod view;

pub use optics::{Comp, Optics};
