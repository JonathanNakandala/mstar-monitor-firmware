//! Observers over the C ABI: watch ranges, the register access log, the bus trace and the executed set.
//!
//! These functions were appended to ABI 4 (no bump: new functions only; Python probes them with `hasattr`). Every table
//! read follows the SPR convention: `*count` receives the total, a `cap` below it is an error, `cap == 0` with a null
//! buffer asks the size. The semantics of the records (block-start pc and icount, store-before, stop at block end) are
//! those of `emu_machine::observe`.

use crate::handle::{EmuHandle, out_slice, put, with_machine};
use emu_machine::{RegUse, WatchAction};

mod records;
#[cfg(test)]
mod tests;

pub use records::*;
use records::{hit, trace};

/// Copies `items` into the caller's buffer under the table convention (see the module comment).
///
/// # Safety
/// `out` must point to `cap` writable `T` (or be null with `cap == 0`); `count` must be null or writable.
pub(crate) unsafe fn copy_table<T: Copy>(
    items: &[T],
    out: *mut T,
    cap: usize,
    count: *mut usize,
) -> Result<(), String> {
    // SAFETY: the caller guarantees `count` is null or writable.
    unsafe { put(count, items.len()) }?;
    // SAFETY: the caller guarantees `out` points to `cap` writable items; null is rejected inside.
    let dest = unsafe { out_slice(out, cap) }?;
    if cap < items.len() {
        return Err(format!("buffer holds {cap}, {} needed", items.len()));
    }
    dest.iter_mut().zip(items).for_each(|(slot, item)| *slot = *item);
    Ok(())
}

/// Adds a watch on `start .. start + len` (`kinds` = `EMU_WATCH_READ | EMU_WATCH_WRITE`, `action` one of `EMU_WATCH_*`);
/// `*out_id` receives its id (never 0). Hits are kept up to 100,000 (older stay).
///
/// # Safety
/// `h` must be a handle pointer; `out_id` must be writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_add(
    h: *mut EmuHandle,
    start: u32,
    len: u32,
    kinds: u32,
    action: u32,
    out_id: *mut u32,
) -> i32 {
    with_machine(h, |m| {
        let kinds = u8::try_from(kinds).map_err(|_| "bad watch kinds")?;
        let action = match action {
            EMU_WATCH_LOG => WatchAction::Log,
            EMU_WATCH_STOP => WatchAction::Stop,
            other => return Err(format!("unknown watch action {other}")),
        };
        let id = m.add_watch(start, len, kinds, action).map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `out_id` is null or writable.
        unsafe { put(out_id, id) }
    })
}

/// Removes a watch; an unknown id is an error.
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_remove(h: *mut EmuHandle, id: u32) -> i32 {
    with_machine(h, |m| if m.remove_watch(id) { Ok(()) } else { Err(format!("no watch {id}")) })
}

/// Copies the recorded hits; `*count` receives how many are kept (`*total`, if not null, how many happened).
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_hits(
    h: *mut EmuHandle,
    out: *mut EmuWatchHit,
    cap: usize,
    count: *mut usize,
    total: *mut u64,
) -> i32 {
    with_machine(h, |m| {
        if !total.is_null() {
            // SAFETY: checked non-null; the caller guarantees it is writable.
            unsafe { put(total, m.watch_hit_count()) }?;
        }
        let hits: Vec<EmuWatchHit> = m.watch_hits().iter().map(hit).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&hits, out, cap, count) }
    })
}

/// Forgets the recorded hits.
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_clear_hits(h: *mut EmuHandle) -> i32 {
    with_machine(h, |m| {
        m.clear_watch_hits();
        Ok(())
    })
}

/// The hit that ended the last run: `*present` is 1 and `*out` filled, or `*present` is 0.
///
/// # Safety
/// `h` must be a handle pointer; `out` and `present` must be writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_stop(h: *mut EmuHandle, out: *mut EmuWatchHit, present: *mut u32) -> i32 {
    with_machine(h, |m| {
        let stop = m.watch_stop();
        // SAFETY: the caller guarantees both pointers are writable (null is rejected inside).
        unsafe {
            put(present, u32::from(stop.is_some()))?;
            if let Some(s) = stop {
                put(out, hit(&s))?;
            }
        }
        Ok(())
    })
}

/// Turns the register access log on (nonzero) or off.
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_reglog_enable(h: *mut EmuHandle, on: u32) -> i32 {
    with_machine(h, |m| {
        m.set_register_log(on != 0);
        Ok(())
    })
}

/// Copies the register log (sorted by address).
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_reglog_read(h: *mut EmuHandle, out: *mut EmuRegUse, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let to_c = |(address, u): (&u32, &RegUse)| EmuRegUse {
            address: *address,
            first_pc: u.first_pc,
            reads: u.reads,
            writes: u.writes,
            first_icount: u.first_icount,
        };
        let log: Vec<EmuRegUse> = m.register_log().iter().map(to_c).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&log, out, cap, count) }
    })
}

/// Empties the register log (it stays on if it was).
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_reglog_clear(h: *mut EmuHandle) -> i32 {
    with_machine(h, |m| {
        m.clear_register_log();
        Ok(())
    })
}

/// Starts the bus trace with room for `cap` records (restarts it if running); `cap == 0` stops it and drops the records.
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_trace_start(h: *mut EmuHandle, cap: usize) -> i32 {
    with_machine(h, |m| {
        m.set_bus_trace(cap);
        Ok(())
    })
}

/// Copies the recorded register accesses; `*count` receives how many are kept, `*total` (if not null) how many happened.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_trace_read(
    h: *mut EmuHandle,
    out: *mut EmuTraceRec,
    cap: usize,
    count: *mut usize,
    total: *mut u64,
) -> i32 {
    with_machine(h, |m| {
        if !total.is_null() {
            // SAFETY: checked non-null; the caller guarantees it is writable.
            unsafe { put(total, m.bus_trace_total()) }?;
        }
        let recs: Vec<EmuTraceRec> = m.bus_trace().iter().map(trace).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&recs, out, cap, count) }
    })
}

/// Turns the executed-set bookkeeping on (the default) or off (a speed switch; the set keeps what it has).
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_executed_track(h: *mut EmuHandle, on: u32) -> i32 {
    with_machine(h, |m| {
        m.set_track_executed(on != 0);
        Ok(())
    })
}

/// Copies the distinct executed addresses, sorted ascending (`Cpu.executed` of the Python machine, by address).
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable u32 (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_executed_read(h: *mut EmuHandle, out: *mut u32, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let addresses = m.executed_addresses();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&addresses, out, cap, count) }
    })
}
