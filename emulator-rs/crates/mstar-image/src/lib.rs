//! The layout of an `MStar` flash or update image: where the partition table and the image descriptor are, and what
//! they say. Bytes in, plain fields out; no checksum, no decompression, no content of any partition is read.
//!
//! One implementation for the Python tools (through `mstar_native`) and the Rust emulator. The Python reference is
//! `mstarfw/core/_pycontainers.py`; `tests/test_image_differential.py` compares the
//! two on every image, including damaged ones, down to the error text. The independent verifier `mstarfw/build/verify.py`
//! deliberately does not use this crate.
//!
//! Layout (see `mstarfw/core/containers.py`): the descriptor (little-endian words) sits below the prefix and names it;
//! the partition table sits at prefix + 0x2000 and starts with an 8-byte magic, a big-endian 16-bit count at +12 and
//! entries of 11 bytes from +14 (id u16, address u32, length u32, flags u8, all big-endian).
#![forbid(unsafe_code)]

mod descriptor;
mod error;
mod find;
mod layout;
mod table;

pub use descriptor::{Descriptor, descriptor_words, parse_descriptor, second_slot_word};
pub use error::ImageError;
pub use find::{find_descriptor, find_descriptor_at, find_table};
pub use layout::{Layout, locate};
pub use table::{Entry, entries_lenient, has_table_at, parse_entries};

/// The 8 magic bytes that start the partition table.
pub const TABLE_MAGIC: [u8; 8] = [0x54, 0x45, 0x4c, 0x09, 0x58, 0x33, 0x69, 0x00];
/// Length of the uncompressed AEON head that follows the prefix.
pub const PREFIX_LENGTH: usize = 0x3800;
/// The partition table sits this far above the prefix.
pub const TABLE_OFFSET_IN_PREFIX: usize = 0x2000;
/// RAM address the prefix is loaded to (second word of the descriptor); the default and the first one tried.
pub const LOAD_ADDRESS: u32 = 0x20_0000;
/// Every load address the descriptor finder knows, in the order tried: the Dell and most images, then the MST9U3
/// projector image (Dell S718QL, 0x180000). The address found is the descriptor's second word (`Layout::desc[1]`).
pub const LOAD_ADDRESSES: [u32; 2] = [LOAD_ADDRESS, 0x18_0000];
/// Flash offset of the descriptor in the Dell and most other images.
pub const DESCRIPTOR_OFFSET: usize = 0x1_0000;
/// Bytes of the table header (magic, fields, count) before the first entry.
pub const TABLE_HEADER: usize = 14;
/// Bytes of one table entry.
pub const ENTRY_SIZE: usize = 11;
/// Entries the lenient reader takes from a table (a damaged count is capped here).
pub const MAX_TABLE_ENTRIES: usize = 512;
/// Entry flag bit: the partition is DEFLATE-compressed.
pub const FLAG_COMPRESSED: u8 = 4;
