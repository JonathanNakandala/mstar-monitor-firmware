//! Parse a disassembly listing, intern its relocation-masked instruction forms and index its 4-grams.
//!
//! This is the hot part of `mstarfw names transfer`: text in (`addr: mnemonic operands`, one instruction per
//! line), packed integer arrays out. Every instruction gets the id of its masked form (immediates and memory offsets
//! above 0xFF and branch targets masked, registers kept); equal ids mean what equal `Listing._h` hashes mean in
//! Python, so the aligner and the n-gram vote see the same equality classes. Ids come from an [`Interner`] shared by the listings being compared: dense, in order of
//! first appearance, independent of any hash seed. Std only, no dependencies, no unsafe. The reference is the Python
//! code `mstarfw/image/_pylisting.py`; `mstarfw/tests/test_listing_core.py` compares the two.
#![forbid(unsafe_code)]

mod forms;
mod ngram;
mod parse;
mod text;

pub use forms::Interner;
pub use ngram::{NgramIndex, ngram_index};
pub use parse::{Parsed, Unsupported, parse, parse_with};
