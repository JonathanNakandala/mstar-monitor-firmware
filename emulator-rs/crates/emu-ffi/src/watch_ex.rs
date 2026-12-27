//! Watches with flags, a pc filter and the deny action, and the hit-list cap (appended to ABI 5, no bump).
//!
//! `emu_watch_add_ex` is `emu_watch_add` plus: `EMU_WATCH_NO_TICK` (the tick handler's accesses do not match), a filter
//! on the pc of the block the access is in, and the action `EMU_WATCH_DENY` (stores only: the store does not happen and
//! the run ends with an error naming the watch, the Python `reservation.Guard`). `emu_hook_watch_seq` is in `hookmem.rs`.

use crate::handle::{EmuHandle, put, with_machine};
use crate::watch::{EMU_WATCH_DENY, EMU_WATCH_LOG, EMU_WATCH_STOP};
use emu_machine::WatchAction;

/// `emu_watch_add_ex` flag: accesses made by the tick handler do not match.
pub const EMU_WATCH_NO_TICK: u32 = 1;

/// As `emu_watch_add`, with `flags` (`EMU_WATCH_NO_TICK`), a pc filter (`pc_hi > pc_lo`: only accesses of a block that
/// starts in `[pc_lo, pc_hi)` match; `pc_hi == 0`: none) and `action` `EMU_WATCH_DENY` (stores only).
///
/// # Safety
/// `h` must be a handle pointer; `out_id` must be writable.
#[unsafe(no_mangle)]
#[allow(clippy::too_many_arguments)]
pub unsafe extern "C" fn emu_watch_add_ex(
    h: *mut EmuHandle,
    start: u32,
    len: u32,
    kinds: u32,
    action: u32,
    flags: u32,
    pc_lo: u32,
    pc_hi: u32,
    out_id: *mut u32,
) -> i32 {
    with_machine(h, |m| {
        let kinds = u8::try_from(kinds).map_err(|_| "bad watch kinds")?;
        let flags = u8::try_from(flags).map_err(|_| "bad watch flags")?;
        let action = match action {
            EMU_WATCH_LOG => WatchAction::Log,
            EMU_WATCH_STOP => WatchAction::Stop,
            EMU_WATCH_DENY => WatchAction::Deny,
            other => return Err(format!("unknown watch action {other}")),
        };
        let pcs = match (pc_lo, pc_hi) {
            (_, 0) => None,
            (lo, hi) if hi > lo => Some((lo, hi)),
            _ => return Err("the pc filter is empty (pc_hi must be above pc_lo, or 0 for none)".into()),
        };
        let id = m.add_watch_ex(start, len, kinds, action, flags, pcs).map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `out_id` is null or writable.
        unsafe { put(out_id, id) }
    })
}

/// Sets the most watch hits kept (the default is 100,000; hits past it are counted, not kept).
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_cap(h: *mut EmuHandle, cap: usize) -> i32 {
    with_machine(h, |m| {
        m.set_watch_cap(cap);
        Ok(())
    })
}
