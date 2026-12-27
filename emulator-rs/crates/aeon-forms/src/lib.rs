//! Instruction generation from the AEON R2 decoder tables: operand corner words for every form and
//! seeded random byte streams, each with the Rust decoder's verdict, so that the assembler and disassembler can be
//! held against the same words. Model versus model: nothing here says anything about silicon.

mod corners;
mod pattern;
mod random;
mod rows;

pub use corners::{Corner, Purpose, corners, edge_values};
pub use pattern::Pattern;
pub use random::{Rng, Step, walk};
pub use rows::{Row, Verdict, decode_text, generate};
