//! Bit-vector terms for the AEON executor's pure ALU core, printed as SMT-LIB2 `QF_BV` (std only).
//!
//! [`Term`] implements `emu_aeon_exec::word::Word`, so the same pure functions the executor runs over `u32`
//! (`emu_aeon_exec::pure`) build a term over symbolic inputs. [`rows`] lists the rows covered and runs the real pure
//! function generically; [`env::emit`] writes one fragment per row; [`sexp`] is a small evaluator for the printed subset.
//!
//! Variable and output conventions (shared with the reference emulator's `sinc_to_smt`):
//!
//! | name | sort | meaning |
//! |---|---|---|
//! | `rD` `rA` `rB` | `(_ BitVec 32)` | register operands, pre-instruction values (`rD` also as a source for compares) |
//! | `CY` `F` `OV` | `(_ BitVec 1)` | flags before the instruction |
//! | `simm0_16`, `uimm3_5`, `iK`, ... | `(_ BitVec w)` | raw immediate field of width `w`, extended inside the term |
//! | `rust_out_rD` `_CY` `_OV` `_F` | 32 or 1 bits | values written (`out_rD` ...); a destination not written has no definition |
//! | `rust_out_MULH` | 32 bits | multiply high SPR 0x2808 when written (no counterpart) |
//! | `rust_pre` | Bool | divisor nonzero (`pre`) |
//! | `rt<n>` | any | shared sub-term (earlier work uses `t<id>`, so both sides can share one file) |

pub mod env;
pub mod print;
pub mod rows;
pub mod sexp;
pub mod term;
mod word_term;

pub use emu_aeon_exec::Quirks;
pub use term::{Bit, Term};
