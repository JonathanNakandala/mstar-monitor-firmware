//! The KTC M27P20P and GP27U OSD engine. The model lives in [`emu_osd::cell`]; this module
//! keeps the walk recorder (all MMIO stores) and the cross-check against the glyph decode.

pub mod capture;
pub mod check;

pub use emu_osd::cell::{engine, render};
