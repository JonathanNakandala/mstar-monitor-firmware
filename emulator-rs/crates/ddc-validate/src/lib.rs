//! DDC/CI validator: pure functions over byte frames, capability strings and timed traces. No transport code: the only
//! way to reach hardware would be to add it, and this crate has no I/O besides reading the files it is given and running the
//! offline emulator binary (`emu ddc`) as a child process.
//!
//! Rules come from the public VESA DDC/CI 1.1 and MCCS 2.2a descriptions (addresses, length byte, checksum, opcodes,
//! timing, capability grammar) plus, for a named board only, the repository's own findings for the Dell vendor opcodes. No spec text is copied.

pub mod board;
pub mod caps;
pub mod cli;
pub mod ddcutil;
pub mod emu;
pub mod explain;
pub mod firmware;
pub mod frame;
pub mod fuzz;
pub mod msg;
pub mod report;
pub mod summary;
pub mod timing;
pub mod trace;
pub mod vcp;
pub mod vendor;

pub use report::{Finding, Severity};
