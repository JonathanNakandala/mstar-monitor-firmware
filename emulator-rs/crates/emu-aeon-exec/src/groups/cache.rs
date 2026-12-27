//! Cache maintenance. There is no cache and no write buffer in the model, so every cache instruction does nothing.
//! Python lists `syncwritebuffer`, `flush_line`, `invalidate_line` and `flush_invalidate` as no-effect
//! (`translate.NO_EFFECT`) and has no semantics for the vendor's `prefetch`, `flush`, `invalidate` and
//! `flush_invalidate_line` (and misreads some encodings as loads); the Rust core treats the
//! whole group as the same no-op [I].

use super::Flow;
use emu_aeon_decode::CacheInsn;

/// Executes a `Cache` instruction.
pub(crate) fn exec(_insn: &CacheInsn) -> Flow {
    Flow::Next
}
