//! The virtual panel: pictures in (60 per second), the Dell UP2718Q firmware's local dimming in the emulator, a model
//! of the LED spread and the LCD, and the result as a canvas for the live window or the exports.
//!
//! Real: the firmware's per-vsync routine from zone statistics to the LED driver packet, and in the closed loop
//! (`closed`) also its main loop, HDR entry, vsync interrupt and SPI transfer. Modelled: the statistics
//! hardware, the light spread and the LCD. Assumed, never measured: every optical constant. Offline; nothing here talks
//! to a monitor.
#![forbid(unsafe_code)]
// Pixel loops over fixed-size buffers; casts are of small counters.
#![allow(clippy::cast_precision_loss, clippy::many_single_char_names)]

pub mod cli;
pub mod closed;
pub mod compose;
pub mod export;
pub mod firmware;
pub mod live;
pub mod patch;
pub mod picture;
pub mod provenance;
pub mod render;
pub mod session;
pub mod source;
