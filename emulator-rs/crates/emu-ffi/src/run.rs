//! Running: blocks, ticks, to a boot phase, and the phase and tick word.

use crate::handle::{EmuHandle, in_slice, put, with_machine};
use emu_machine::Phase;

pub(crate) fn phase_code(p: Phase) -> u32 {
    match p {
        Phase::Stage1 => 0,
        Phase::Stage2 => 1,
        Phase::Prefix => 2,
        Phase::App => 3,
    }
}

/// Runs at least `n` more instructions, in whole blocks, ticks delivered (`Machine::step`); `icount` can end up
/// to 63 past the target.
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_step(h: *mut EmuHandle, n: u64) -> i32 {
    with_machine(h, |m| m.step(n).map_err(|e| e.to_string()))
}

/// Runs to the entry of `phase` (1 stage 2, 2 prefix, 3 application); the phase hook there has not run yet.
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_run_to_phase(h: *mut EmuHandle, phase: u32) -> i32 {
    with_machine(h, |m| {
        let target = match phase {
            1 => Phase::Stage2,
            2 => Phase::Prefix,
            3 => Phase::App,
            _ => return Err(format!("phase {phase} is not 1 (stage 2), 2 (prefix) or 3 (application)")),
        };
        m.run_to_phase(target).map(|_| ()).map_err(|e| e.to_string())
    })
}

/// Runs main-loop passes until `ticks` of virtual time have passed (`Machine::run_ticks`); `*passes` receives the passes made.
///
/// # Safety
/// `h` must be a handle pointer; `passes` must be null-checked-writable (an error status if null).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_run_ticks(h: *mut EmuHandle, ticks: u32, limit: u64, passes: *mut u64) -> i32 {
    with_machine(h, |m| {
        let made = m.run_ticks(ticks, limit).map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `passes` is null or writable.
        unsafe { put(passes, made) }
    })
}

/// Runs until `pc` is one of `stops[0..n]` (`Machine::run_until`; the starting pc does not count) or `limit` instructions.
///
/// # Safety
/// `h` must be a handle pointer; `stops` must point to `n` readable u32 (or be null with `n == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_run_until(h: *mut EmuHandle, stops: *const u32, n: usize, limit: u64) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `stops` points to `n` readable u32; null is rejected inside.
        let list = unsafe { in_slice(stops, n) }?;
        m.run_until(list, limit).map(|_| ()).map_err(|e| e.to_string())
    })
}

/// The boot phase reached: 0 stage 1, 1 stage 2, 2 prefix, 3 application.
///
/// # Safety
/// `h` must be a handle pointer; `out` must be writable (error status if null).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_phase(h: *mut EmuHandle, out: *mut u32) -> i32 {
    // SAFETY: the caller guarantees `out` is null or writable.
    with_machine(h, |m| unsafe { put(out, phase_code(m.phase())) })
}

/// The tick word (virtual time), Python `Machine.now`.
///
/// # Safety
/// `h` must be a handle pointer; `out` must be writable (error status if null).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_now(h: *mut EmuHandle, out: *mut u32) -> i32 {
    with_machine(h, |m| {
        let now = m.now().map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `out` is null or writable.
        unsafe { put(out, now) }
    })
}

/// Skips forward in virtual time without executing.
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_advance(h: *mut EmuHandle, ticks: u32) -> i32 {
    with_machine(h, |m| m.advance(ticks).map_err(|e| e.to_string()))
}
