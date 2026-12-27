//! Hardware confidence-ladder scorer. Input: the instructions of functions (decoded from image or object
//! bytes, or parsed from a listing) and a board; output: an `aeon.confidence_score/1` record with a grade A to D per
//! function, the rungs, the caps and the admitted unconfirmed forms.
//!
//! The scorer reads every fact from the data files (tiers, shapes and bans from the confidence file, SPR effects and
//! MMIO windows from the target layers) and every rung result from recorded evidence. It computes only the tier gate
//! (rung 0) itself. A grade is a summary of model agreement, never a statement about silicon and never a permission
//! to write anything. Anything missing, unreadable or unprovable lowers the grade (fail closed).
#![forbid(unsafe_code)]
// "MMIO" is a name here, not an identifier.
#![allow(clippy::doc_markdown)]

pub mod classify;
pub mod ctx;
pub mod elf;
pub mod evidence;
pub mod facts;
pub mod grade;
pub mod input;
pub mod item;
pub mod listing;
pub mod record;
pub mod regs;
pub mod score;
pub mod subject;

pub use classify::Class;
pub use ctx::Ctx;
pub use evidence::Evidence;
pub use grade::{Flag, Grade};
pub use score::{Function, Run, Scored, score};

#[cfg(test)] // on a line of its own: clippy lets tests unwrap only when it sees this
#[cfg(compiler_data)]
mod tests;
