//! The opaque handle, the registry that makes stale handles harmless, and the one guard every entry point goes through.
//!
//! A handle is an `Rc`-based machine, so it is not `Send`: it lives on the thread that created it. Every pointer given to
//! the library is looked up in a per-thread registry of live handles before it is dereferenced, which turns a null
//! pointer, a double destroy, a use after destroy and a handle used from another thread into an error status instead of
//! undefined behaviour. (A pointer that was never a handle but happens to equal a live address cannot be told apart; the
//! caller contract in `include/emu_ffi.h` still applies.)

use emu_machine::Machine;
use std::cell::{Cell, RefCell};
use std::collections::{BTreeSet, HashSet};
use std::ffi::CString;
use std::panic::{AssertUnwindSafe, catch_unwind};

/// Status: success.
pub const EMU_OK: i32 = 0;
/// Status: the call failed; see `emu_last_error`.
pub const EMU_ERR: i32 = 1;
/// Status: a panic was caught at the boundary (a bug); the handle refuses further calls except destroy.
pub const EMU_PANIC: i32 = 2;

/// Opaque to C. Single-thread: create, use and destroy on one thread.
pub struct EmuHandle {
    pub(crate) machine: Option<Machine>,
    pub(crate) eeprom: bool,
    /// Addresses of the hooks installed through `emu_add_hook` (the machine's own hooks are not listed).
    pub(crate) hooks: BTreeSet<u32>,
    error: CString,
    poisoned: bool,
}

impl EmuHandle {
    pub(crate) fn new() -> Self {
        Self { machine: None, eeprom: false, hooks: BTreeSet::new(), error: CString::default(), poisoned: false }
    }

    fn set_error(&mut self, message: &str) {
        self.error = text(message);
    }

    pub(crate) fn error_ptr(&self) -> *const std::ffi::c_char {
        self.error.as_ptr()
    }

    pub(crate) fn machine(&mut self) -> Result<&mut Machine, String> {
        self.machine.as_mut().ok_or_else(|| "no machine loaded (call emu_load_flash first)".to_string())
    }
}

fn text(message: &str) -> CString {
    CString::new(message.replace('\0', " ")).unwrap_or_default()
}

thread_local! {
    static LAST: RefCell<CString> = RefCell::new(CString::default());
    static LIVE: RefCell<HashSet<usize>> = RefCell::new(HashSet::new());
    /// True while a library call runs on this thread (a callback into the caller may be running inside it).
    static BUSY: Cell<bool> = const { Cell::new(false) };
}

/// Records an error with no handle to put it on (thread-local) and returns [`EMU_ERR`].
pub(crate) fn fail(message: &str) -> i32 {
    LAST.with(|l| *l.borrow_mut() = text(message));
    EMU_ERR
}

pub(crate) fn last_thread_error() -> *const std::ffi::c_char {
    LAST.with(|l| l.borrow().as_ptr())
}

pub(crate) fn register(h: *mut EmuHandle) {
    LIVE.with(|s| s.borrow_mut().insert(h as usize));
}

/// True if `h` was returned by `emu_create` on this thread and has not been destroyed.
pub(crate) fn is_live(h: *const EmuHandle) -> bool {
    !h.is_null() && LIVE.with(|s| s.borrow().contains(&(h as usize)))
}

pub(crate) fn unregister(h: *mut EmuHandle) -> bool {
    LIVE.with(|s| s.borrow_mut().remove(&(h as usize)))
}

/// True while a library call is running on this thread: calls made from a callback are re-entrant and refused.
pub(crate) fn busy() -> bool {
    BUSY.with(Cell::get)
}

/// Marks the thread busy for the guard's lifetime.
struct BusyGuard;

impl BusyGuard {
    fn enter() -> Self {
        BUSY.with(|b| b.set(true));
        Self
    }
}

impl Drop for BusyGuard {
    fn drop(&mut self) {
        BUSY.with(|b| b.set(false));
    }
}

/// Runs `f` on the handle: validates it, converts an `Err` to [`EMU_ERR`] (message kept on the handle) and a panic to
/// [`EMU_PANIC`] (the handle is then poisoned: its state may be half-updated).
pub(crate) fn call(h: *mut EmuHandle, f: impl FnOnce(&mut EmuHandle) -> Result<(), String>) -> i32 {
    if busy() {
        return fail("re-entrant call: a callback may not call the library");
    }
    if !is_live(h) {
        return fail("null, destroyed or foreign-thread handle");
    }
    // SAFETY: `h` is in this thread's registry, so `emu_create` made it on this thread and `emu_destroy` has not run.
    // The type is not `Send` through any safe path and the registry is per thread, so no other thread holds it; the
    // busy flag set below makes every re-entrant call (from a registered callback) return before it makes a reference,
    // so nothing aliases this one while it lives.
    let handle = unsafe { &mut *h };
    if handle.poisoned {
        handle.set_error("handle poisoned by an earlier internal panic; destroy it");
        return EMU_PANIC;
    }
    let _busy = BusyGuard::enter();
    match catch_unwind(AssertUnwindSafe(|| f(handle))) {
        Ok(Ok(())) => {
            handle.error = CString::default();
            EMU_OK
        }
        Ok(Err(message)) => {
            handle.set_error(&message);
            EMU_ERR
        }
        Err(_) => {
            handle.poisoned = true;
            handle.set_error("internal panic caught at the C boundary");
            EMU_PANIC
        }
    }
}

/// [`call`] for the usual case: the handle has a machine.
pub(crate) fn with_machine(h: *mut EmuHandle, f: impl FnOnce(&mut Machine) -> Result<(), String>) -> i32 {
    call(h, |handle| f(handle.machine()?))
}

/// A writable out-buffer of `len` items from the caller. Null is allowed only with `len == 0`.
///
/// # Safety
/// `ptr` must point to `len` writable, initialised-or-not items of `T` that nothing else accesses for the call.
pub(crate) unsafe fn out_slice<'a, T>(ptr: *mut T, len: usize) -> Result<&'a mut [T], String> {
    if len == 0 {
        return Ok(&mut []);
    }
    if ptr.is_null() {
        return Err("null buffer with nonzero length".into());
    }
    if len.checked_mul(size_of::<T>()).is_none_or(|b| b > isize::MAX as usize) {
        return Err("buffer length overflows".into());
    }
    // SAFETY: non-null, length checked against isize::MAX, validity and exclusivity per this function's contract.
    Ok(unsafe { std::slice::from_raw_parts_mut(ptr, len) })
}

/// A readable in-buffer of `len` items from the caller. Null is allowed only with `len == 0`.
///
/// # Safety
/// `ptr` must point to `len` readable items of `T` that nothing mutates for the call.
pub(crate) unsafe fn in_slice<'a, T>(ptr: *const T, len: usize) -> Result<&'a [T], String> {
    if len == 0 {
        return Ok(&[]);
    }
    if ptr.is_null() {
        return Err("null buffer with nonzero length".into());
    }
    if len.checked_mul(size_of::<T>()).is_none_or(|b| b > isize::MAX as usize) {
        return Err("buffer length overflows".into());
    }
    // SAFETY: non-null, length checked against isize::MAX, validity per this function's contract.
    Ok(unsafe { std::slice::from_raw_parts(ptr, len) })
}

/// Writes `value` through a caller out-pointer.
///
/// # Safety
/// `ptr` must be null or point to a writable `T`.
pub(crate) unsafe fn put<T>(ptr: *mut T, value: T) -> Result<(), String> {
    // SAFETY: the caller guarantees `ptr` is null or writable; `as_mut` handles null.
    match unsafe { ptr.as_mut() } {
        Some(slot) => {
            *slot = value;
            Ok(())
        }
        None => Err("null out-pointer".into()),
    }
}
