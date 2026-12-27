//! Shared vocabulary of the emulator: addresses, access widths, register indices, the error enum and the
//! state-hash field set. No behaviour lives here, so every other crate can depend on it without a cycle.
//!
//! Evidence tags used in the docs of this workspace: [C] confirmed by running code or reading bytes,
//! [I] inferred, [U] unknown.

mod addr;
pub mod dump;
mod error;
mod reg;
mod state;
mod width;

pub use addr::Addr;
pub use error::{EmuError, EmuResult};
pub use reg::{Reg, Spr};
pub use state::StateFields;
pub use width::Width;

/// Version of the C ABI exported by `emu-ffi`; bumped on any incompatible change there.
pub const ABI_VERSION: u32 = 4;
