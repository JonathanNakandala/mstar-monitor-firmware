//! `emu_add_hook` / `emu_remove_hook`: a caller function that runs when execution reaches an address.
//!
//! Like the MMIO callback, a hook is a call out of the library during a run, so the same two rules hold: every library
//! call made from inside it is refused (it cannot add or remove hooks, not even its own; return an action instead), and
//! it must not unwind. Hooks are build configuration: snapshots do not hold them and `emu_load_flash` drops them. A
//! hook cannot replace one of the machine's own hooks (phase gates, delay skips, the assert trap, the flash-read
//! recorder); only addresses without a hook, or with one of the caller's, are accepted.

use crate::handle::{EmuHandle, call};
use std::ffi::c_void;

/// Hook action: execute the instruction at the hooked address as usual.
pub const EMU_HOOK_RUN: u32 = 0;
/// Hook action: continue at the pc the hook wrote through `pc` (an unchanged pc runs the instruction as usual).
pub const EMU_HOOK_REDIRECT: u32 = 1;
/// Hook action: stop the run at the hooked address (`emu_run_until` and `emu_call` end there; `emu_step` and
/// `emu_run_ticks` end there too).
pub const EMU_HOOK_STOP: u32 = 2;

/// The hook function: `regs` points to r0..r31 (read and write), `pc` to the hooked address (in) and the redirect
/// target (out, used only with [`EMU_HOOK_REDIRECT`]). Returns one of `EMU_HOOK_*`; another value ends the run with
/// an error.
pub type EmuHookFn = unsafe extern "C" fn(ctx: *mut c_void, regs: *mut u32, pc: *mut u32) -> u32;

/// Installs `function` at `addr`, replacing a hook of the caller's at the same address.
///
/// # Safety
/// `h` must be a handle pointer; `function` must be a valid function that does not unwind and tolerates being called
/// from the thread that owns the handle with `ctx`; whatever `ctx` points to must stay valid until the hook is removed,
/// the handle destroyed or another flash image loaded.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_add_hook(
    h: *mut EmuHandle,
    addr: u32,
    function: Option<EmuHookFn>,
    ctx: *mut c_void,
) -> i32 {
    call(h, |handle| {
        let function = function.ok_or("null hook function")?;
        let mine = handle.hooks.contains(&addr);
        let machine = handle.machine()?;
        if machine.has_hook(addr) && !mine {
            return Err(format!("{addr:#x} already holds a machine hook; a caller hook cannot replace it"));
        }
        machine.add_call_hook(addr, move |regs, pc| {
            // SAFETY: `function` and `ctx` were given to `emu_add_hook`, whose contract is that the function is
            // callable with this context while the hook is installed; `regs` and `pc` are live and writable.
            Ok(unsafe { function(ctx, regs.as_mut_ptr(), pc) })
        });
        handle.hooks.insert(addr);
        Ok(())
    })
}

/// Removes the caller's hook at `addr`. An address without a caller hook (including one with a machine hook) is an
/// error and nothing changes.
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_remove_hook(h: *mut EmuHandle, addr: u32) -> i32 {
    call(h, |handle| {
        if !handle.hooks.remove(&addr) {
            return Err(format!("no caller hook at {addr:#x}"));
        }
        handle.machine()?.remove_hook(addr);
        Ok(())
    })
}
