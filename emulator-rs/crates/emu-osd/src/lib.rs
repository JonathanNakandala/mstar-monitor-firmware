//! OSD observer and renderer for the Dell UP2718Q. Two read-only hooks, at the stock draw primitive and at
//! `ShowWindow`, record every call into a log (`emu.osd.log/1`); a renderer reconstructs the picture from that log and the
//! OSD partitions of the image (0810 bitmaps, 0820 strings, 0110 to 0122 fonts). There is no model of the 2D engine or
//! the OSD plane: the picture is built from what the firmware asked for. Evidence tags: [C] confirmed, [I] inferred.
#![forbid(unsafe_code)]
// Pixel geometry: x, y, w, h, r, g, b and the like are the domain's own names.
// Every index is bounded by a clip rectangle, a checked length or a register number validated against 32.
#![allow(
    clippy::many_single_char_names,
    clippy::similar_names,
    clippy::indexing_slicing,
    clippy::chunks_exact_to_as_chunks
)]

pub mod cell;
pub mod cellstate;
pub mod glyphcell;
pub mod gop;
pub mod gopdraw;
pub mod hook;
mod inflate;
pub mod log;
pub mod map;
mod mapgop;
mod mapsam;
pub mod render;
pub mod res;
pub mod textsrc;

pub use inflate::inflate;
pub use log::{Draw, Entry, OsdLog};
pub use map::OsdMap;
pub use mapgop::{Focus, GopSpec, RectOrder, Regw};
