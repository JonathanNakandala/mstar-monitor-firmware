//! The byte loops of `mstarfw.image.pmdiscover` and `pmbank`, which stay the reference (and keep every threshold).
//!
//! These are SEALED detectors: PM bank bytes are read in memory and only offsets, masks of positions and counts come
//! out. Nothing here logs, formats or hashes input bytes, and no function panics on input (so no panic message can
//! carry a byte).

pub mod detect;
pub mod flow;
pub mod mirror;

#[cfg(test)]
mod tests;
