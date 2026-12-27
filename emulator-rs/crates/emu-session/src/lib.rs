//! The automation session of the emulator: a machine loaded from an image and a board profile,
//! driven by JSON lines on stdin and stdout (`emu serve`, schema `emu.serve/1`, `docs/serve.md`).
//!
//! Nothing here opens a socket, spawns a process, reads the environment or touches a device: the crate has no transport
//! types and a test checks its dependency list. Files are written only below the scratch directory the server was started
//! with; memory is read only from the emulated RAM (`policy`).
#![forbid(unsafe_code)]
// Every op returns `Reply`; the failure codes and what raises them are the table in `docs/serve.md`.
#![allow(clippy::missing_errors_doc)]

mod boot;
mod capture;
mod cellcap;
mod dbgops;
mod dcacheops;
mod ddcexpect;
mod ddcirq;
pub mod ddcmsg;
mod ddcobs;
mod ddcop;
pub mod edid;
pub mod expect;
mod flash;
pub mod hooks;
pub mod host;
mod loaded;
mod ops;
pub mod policy;
mod powercycle;
pub mod pred;
pub mod proto;
pub mod scenario;
mod server;
mod snap;
mod stackops;
pub mod trace;
mod trustops;
mod until;
pub mod watch;
pub mod write;

pub use boot::load;
pub use capture::{Capture, Picture};
pub use emu_machine::events::EventState;
pub use host::ddc_map_of;
pub use loaded::{Loaded, MAX_INSNS, MAX_TICKS};
pub use server::{MAX_LINE, OPS, Server, serve};
