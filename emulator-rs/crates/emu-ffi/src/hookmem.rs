//! `emu_add_hook_scoped` and the `emu_hook_*` accessors (ABI 5): a caller hook that may read and write memory and
//! the strict register table while it runs.
//!
//! The plain `emu_add_hook` hook sees registers only, because every library call made from inside a run is refused.
//! A scoped hook gets an opaque `EmuHookScope *` as a fourth argument; the `emu_hook_*` functions take it instead of a
//! handle and work only while that hook is running, on the thread that runs it. The pointer is checked against the one
//! scope the thread has active, so a stale or foreign pointer is an error, not a use after free. They never run code,
//! add or remove hooks or touch the snapshot; the rules for the hook itself (no unwinding, no other library call) are
//! those of `emu_add_hook`. Errors are reported through `emu_last_error(NULL)` (the thread's last error).

use crate::getters::{access_text, phase_text};
use crate::handle::{EmuHandle, call, fail, in_slice, out_slice, put};
use emu_core::Width;
use emu_machine::HookCtx;
use std::cell::Cell;
use std::ffi::{c_char, c_void};
use std::panic::{AssertUnwindSafe, catch_unwind};

/// Opaque: the scope of one running hook.
pub struct EmuHookScope {
    _private: [u8; 0],
}

/// A scoped hook: `regs` points to r0..r31 (read and write), `pc` to the hooked address and the redirect target, `scope`
/// to the accessors' handle (valid until the hook returns). Returns one of `EMU_HOOK_*`; another value ends the run.
pub type EmuHookScopedFn =
    unsafe extern "C" fn(ctx: *mut c_void, regs: *mut u32, pc: *mut u32, scope: *mut EmuHookScope) -> u32;

thread_local! {
    static ACTIVE: Cell<*mut c_void> = const { Cell::new(std::ptr::null_mut()) };
}

/// Installs a scoped hook at `addr`, replacing a hook of the caller's there (a machine hook cannot be replaced).
///
/// # Safety
/// As `emu_add_hook`: `function` must not unwind and must tolerate being called on the handle's thread with `ctx`,
/// which must stay valid until the hook is removed, the handle destroyed or another flash image loaded. It must not
/// keep `scope` after returning.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_add_hook_scoped(
    h: *mut EmuHandle,
    addr: u32,
    function: Option<EmuHookScopedFn>,
    ctx: *mut c_void,
) -> i32 {
    call(h, |handle| {
        let function = function.ok_or("null hook function")?;
        let mine = handle.hooks.contains(&addr);
        let machine = handle.machine()?;
        if machine.has_hook(addr) && !mine {
            return Err(format!("{addr:#x} already holds a machine hook; a caller hook cannot replace it"));
        }
        machine.add_call_hook_ctx(addr, move |regs, pc, hook_ctx| {
            let scope: *mut c_void = std::ptr::from_mut(hook_ctx).cast();
            let outer = ACTIVE.replace(scope);
            // SAFETY: `function` and `ctx` were given to `emu_add_hook_scoped`, whose contract makes the call valid;
            // `regs` and `pc` are live and writable; `scope` is valid until this call returns and `hook_ctx` is not
            // used again meanwhile.
            let action = unsafe { function(ctx, regs.as_mut_ptr(), pc, scope.cast()) };
            ACTIVE.set(outer);
            Ok(action)
        });
        handle.hooks.insert(addr);
        Ok(())
    })
}

/// Runs `f` on the active scope if `scope` is it; any failure is the thread's last error.
fn with_scope(scope: *mut EmuHookScope, f: impl FnOnce(&mut HookCtx<'_>) -> Result<(), String>) -> i32 {
    let active = ACTIVE.get();
    if scope.is_null() || scope.cast::<c_void>() != active {
        return fail("emu_hook_*: not the scope of a running hook");
    }
    // SAFETY: `active` was set from a live `&mut HookCtx` by the hook wrapper that is still on this thread's stack
    // (it is cleared before that wrapper returns), and nothing else uses that reference while the hook function runs.
    let ctx = unsafe { &mut *active.cast::<HookCtx<'_>>() };
    match catch_unwind(AssertUnwindSafe(|| f(ctx))) {
        Ok(Ok(())) => 0,
        Ok(Err(message)) => fail(&message),
        Err(_) => fail("internal panic caught in an emu_hook_* call"),
    }
}

/// Side-effect-free read of `len` bytes (as `emu_read_mem`; register space is refused).
///
/// # Safety
/// `scope` from the running hook; `buf` points to `len` writable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_read(scope: *mut EmuHookScope, addr: u32, buf: *mut u8, len: usize) -> i32 {
    with_scope(scope, |c| {
        // SAFETY: the caller guarantees `buf` points to `len` writable bytes.
        let out = unsafe { out_slice(buf, len) }?;
        out.copy_from_slice(&c.read(addr, len).map_err(|e| e.to_string())?);
        Ok(())
    })
}

/// Writes `len` bytes byte by byte through the bus (as `emu_write_mem`).
///
/// # Safety
/// `scope` from the running hook; `buf` points to `len` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_write(scope: *mut EmuHookScope, addr: u32, buf: *const u8, len: usize) -> i32 {
    with_scope(scope, |c| {
        // SAFETY: the caller guarantees `buf` points to `len` readable bytes.
        let data = unsafe { in_slice(buf, len) }?;
        c.write(addr, data).map_err(|e| e.to_string())
    })
}

fn width(bytes: u32) -> Result<Width, String> {
    match bytes {
        1 => Ok(Width::Byte),
        2 => Ok(Width::Half),
        4 => Ok(Width::Word),
        other => Err(format!("width {other} is not 1, 2 or 4")),
    }
}

/// A load of 1, 2 or 4 bytes as the firmware issues it (register space allowed, with its side effects).
///
/// # Safety
/// `scope` from the running hook; `out` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_load(scope: *mut EmuHookScope, addr: u32, bytes: u32, out: *mut u32) -> i32 {
    with_scope(scope, |c| {
        let value = c.load(addr, width(bytes)?).map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `out` is writable (null is rejected inside).
        unsafe { put(out, value) }
    })
}

/// A store of 1, 2 or 4 bytes as the firmware issues it.
///
/// # Safety
/// `scope` from the running hook.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_store(scope: *mut EmuHookScope, addr: u32, bytes: u32, value: u32) -> i32 {
    with_scope(scope, |c| c.store(addr, width(bytes)?, value).map_err(|e| e.to_string()))
}

/// The tick counter word (`machine.now` from inside a hook).
///
/// # Safety
/// `scope` from the running hook; `out` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_now(scope: *mut EmuHookScope, out: *mut u32) -> i32 {
    with_scope(scope, |c| {
        let value = c.now().map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `out` is writable (null is rejected inside).
        unsafe { put(out, value) }
    })
}

/// How many watch hits have happened so far (the `seq` of the last one; 0 if none): a mark of where in the hit order this
/// hook ran. The hits with a larger `seq` came after it.
///
/// # Safety
/// `scope` from the running hook; `out` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_watch_seq(scope: *mut EmuHookScope, out: *mut u64) -> i32 {
    // SAFETY: the caller guarantees `out` is writable (null is rejected inside).
    with_scope(scope, |c| unsafe { put(out, c.watch_seq()) })
}

/// `*present` = 1 if the strict register table has an entry at `address`.
///
/// # Safety
/// `scope` from the running hook; `present` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_table_has(scope: *mut EmuHookScope, address: u32, present: *mut u32) -> i32 {
    // SAFETY: the caller guarantees `present` is writable (null is rejected inside).
    with_scope(scope, |c| unsafe { put(present, u32::from(c.table_has(address))) })
}

/// Adds an entry unless there is one (`*added` = 1 if added); `access` is `EMU_TABLE_READ | EMU_TABLE_WRITE`.
///
/// # Safety
/// `scope` from the running hook; `phase` a NUL-terminated string; `added` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_table_add(
    scope: *mut EmuHookScope,
    address: u32,
    access: u32,
    phase: *const c_char,
    added: *mut u32,
) -> i32 {
    with_scope(scope, |c| {
        // SAFETY: the caller guarantees `phase` is a NUL-terminated string (null is rejected inside).
        let phase = unsafe { phase_text(phase) }?;
        let was = c.table_add_if_absent(address, access_text(access)?, phase).map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `added` is writable (null is rejected inside).
        unsafe { put(added, u32::from(was)) }
    })
}

/// Removes the entry at `address` (no entry is not an error).
///
/// # Safety
/// `scope` from the running hook.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_hook_table_remove(scope: *mut EmuHookScope, address: u32) -> i32 {
    with_scope(scope, |c| {
        c.table_remove(address);
        Ok(())
    })
}
