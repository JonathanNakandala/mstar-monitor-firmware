//! What display modes a monitor firmware offers: its EDIDs (base block, CTA-861, `DisplayID`), which input serves
//! each one where the firmware shows that, and its input timing recognition table. Bytes in, plain values out.
//!
//! Serial numbers are never decoded into the output; only the kind of serial is reported. Of an `MStar` image only the
//! partition table and the compressed application are parsed, except for EDIDs in the images and partition listed in
//! `data/display-modes/screened-partitions.json`.

pub mod base;
pub mod bytes;
pub mod cta;
pub mod displayid;
pub mod edid;
pub mod image;
pub mod library;
pub mod mode;
pub mod ports;
pub mod render;
pub mod report;
pub mod screened;
pub mod tables;
pub mod timing;
pub mod unread;

/// The version of the JSON document this crate writes.
pub const SCHEMA: &str = "emu.display-modes/1";
