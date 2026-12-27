//! Stable C ABI over the emulator: the OPTIONAL Python hook.
//!
//! Rules: one opaque handle; every function returns a status (0 ok, 1 error, 2 caught panic)
//! and never unwinds across the boundary (`catch_unwind` on every entry); the last error is kept per handle and in a
//! thread-local for calls without a valid handle; [`emu_abi_version`] is checked by the Python side before anything else.
//! A handle holds `Rc`-based state and is single-thread: create, use and destroy it on one thread (enforced by a
//! per-thread registry, see `handle.rs`). The hand-written header is `include/emu_ffi.h`; it is the contract.
//!
//! ABI bump rule: [`emu_core::ABI_VERSION`] changes (and `emu_ffi.h` with it) whenever a function signature, a status
//! meaning or a `#[repr(C)]` layout changes; new functions appended at the end do not need a bump but Python probes
//! them with `hasattr` (ABI 4 widened the contract with write, set-register, call and hook entry points, so it bumped). The state-fields struct carries its own `version` and `size` and is checked on every call.
//! Callbacks (`emu_register_callback`) and hooks (`emu_add_hook`) are the places the library calls out; re-entrant library calls from inside
//! one are refused (see `callback.rs`). This is the only crate in the workspace allowed `unsafe`.
#![allow(unsafe_code)]
#![allow(clippy::missing_safety_doc)]

mod attach;
mod board;
mod call;
mod callback;
#[cfg(test)]
mod callback_tests;
mod cpu8051;
mod cpu8051_model;
mod cpu8051_ops;
#[cfg(test)]
mod cpu8051_tests;
mod ddc;
mod edit;
mod fields;
#[cfg(test)]
mod getter_tests;
mod getters;
mod handle;
mod hook;
mod hookmem;
mod learn;
#[cfg(test)]
mod learn_tests;
mod mem;
#[cfg(test)]
mod observer_tests;
mod quirks;
mod run;
mod snap;
mod step_insn;
#[cfg(test)]
mod step_tests;
#[cfg(test)]
mod tests;
mod watch;
mod watch_ex;
#[cfg(test)]
mod watch_ex_tests;

pub use attach::*;
pub use board::*;
pub use call::*;
pub use callback::*;
pub use cpu8051::*;
pub use cpu8051_model::{EVENT_SFR, EVENT_XREAD, EVENT_XWRITE, Emu8051ModelFn};
pub use cpu8051_ops::*;
pub use ddc::*;
pub use edit::*;
pub use fields::*;
pub use getters::*;
pub use handle::{EMU_ERR, EMU_OK, EMU_PANIC, EmuHandle};
pub use hook::*;
pub use hookmem::*;
pub use learn::*;
pub use mem::*;
pub use quirks::*;
pub use run::*;
pub use snap::*;
pub use step_insn::*;
pub use watch::*;
pub use watch_ex::*;

use emu_core::ABI_VERSION;
use emu_machine::Machine;
use handle::{busy, call, fail, in_slice, is_live, last_thread_error, register, unregister};
use std::ffi::c_char;
use std::panic::{AssertUnwindSafe, catch_unwind};

/// The ABI version (`emu_core::ABI_VERSION`). Python refuses a library whose number it does not know.
#[unsafe(no_mangle)]
pub extern "C" fn emu_abi_version() -> u32 {
    ABI_VERSION
}

/// Creates a handle with no machine loaded. Returns null only if a panic was caught.
#[unsafe(no_mangle)]
pub extern "C" fn emu_create() -> *mut EmuHandle {
    catch_unwind(|| {
        let h = Box::into_raw(Box::new(EmuHandle::new()));
        register(h);
        h
    })
    .unwrap_or(std::ptr::null_mut())
}

/// Destroys a handle. Null, an already destroyed handle and a handle of another thread return an error status and do
/// nothing (the second is how a double free is refused).
///
/// # Safety
/// `h` must be null or a pointer from [`emu_create`] on this thread; the registry refuses the stale ones.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_destroy(h: *mut EmuHandle) -> i32 {
    if busy() {
        return fail("emu_destroy: re-entrant call from a callback");
    }
    if !unregister(h) {
        return fail("emu_destroy: null, already destroyed or foreign-thread handle");
    }
    // SAFETY: the registry held `h`, so it came from `Box::into_raw` in `emu_create` and is removed exactly once.
    match catch_unwind(AssertUnwindSafe(|| drop(unsafe { Box::from_raw(h) }))) {
        Ok(()) => EMU_OK,
        Err(_) => handle::EMU_PANIC,
    }
}

/// Loads a 16 MiB flash image and builds the machine (replacing any machine already loaded; attachments are lost).
///
/// # Safety
/// `h` must be a live handle and `data` must point to `len` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_load_flash(h: *mut EmuHandle, data: *const u8, len: usize) -> i32 {
    call(h, |handle| {
        // SAFETY: the caller guarantees `data` points to `len` readable bytes; null is rejected inside.
        let image = unsafe { in_slice(data, len) }?;
        let machine = Machine::from_flash(image).map_err(|e| e.to_string())?;
        handle.machine = Some(machine);
        handle.eeprom = false;
        handle.hooks.clear();
        Ok(())
    })
}

/// Swaps the flash chip under the loaded machine: state, attachments and callbacks stay.
/// `len` must be 16 MiB; a wrong size is an error and changes nothing.
///
/// # Safety
/// `h` must be a handle pointer and `data` must point to `len` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_set_flash(h: *mut EmuHandle, data: *const u8, len: usize) -> i32 {
    call(h, |handle| {
        // SAFETY: the caller guarantees `data` points to `len` readable bytes; null is rejected inside.
        let image = unsafe { in_slice(data, len) }?;
        handle.machine()?.set_flash(image).map_err(|e| e.to_string())
    })
}

/// The last error message for `h` (or the thread's, if `h` is not a live handle). Valid until the next call on the handle.
///
/// # Safety
/// `h` must be null or a handle pointer; stale ones are detected, not dereferenced.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_last_error(h: *const EmuHandle) -> *const c_char {
    if !busy() && is_live(h) {
        // SAFETY: `h` is in this thread's registry, so it points to a live `EmuHandle` of this thread.
        unsafe { &*h }.error_ptr()
    } else {
        last_thread_error()
    }
}
