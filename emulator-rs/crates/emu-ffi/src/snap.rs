//! Snapshot and restore, with library-allocated buffers freed by `emu_free`.

use crate::handle::{EMU_OK, EmuHandle, fail, in_slice, put, with_machine};
use std::cell::RefCell;
use std::collections::HashMap;

thread_local! {
    /// Buffers handed out by `emu_snapshot` on this thread: pointer to length, so `emu_free` can refuse a stranger.
    static BUFFERS: RefCell<HashMap<usize, usize>> = RefCell::new(HashMap::new());
}

/// Takes a snapshot; `*buf` receives a library-allocated buffer of `*len` bytes that the caller frees with [`emu_free`].
/// Hooks, the strict table and the attached EEPROM are build configuration, not part of it.
///
/// # Safety
/// `h` must be a handle pointer; `buf` and `len` must be writable (error status if null).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_snapshot(h: *mut EmuHandle, buf: *mut *mut u8, len: *mut usize) -> i32 {
    with_machine(h, |m| {
        if buf.is_null() || len.is_null() {
            return Err("null out-pointer".into());
        }
        let bytes = m.snapshot().into_boxed_slice();
        let n = bytes.len();
        let ptr = Box::into_raw(bytes).cast::<u8>();
        BUFFERS.with(|b| b.borrow_mut().insert(ptr as usize, n));
        // SAFETY: both out-pointers were checked non-null and the caller guarantees they are writable.
        unsafe {
            put(buf, ptr)?;
            put(len, n)
        }
    })
}

/// Restores a snapshot onto a machine built the same way (same image, same attachments). A bad snapshot is rejected before
/// anything changes.
///
/// # Safety
/// `h` must be a handle pointer; `data` must point to `len` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_restore(h: *mut EmuHandle, data: *const u8, len: usize) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `data` points to `len` readable bytes; null is rejected inside.
        let bytes = unsafe { in_slice(data, len) }?;
        m.restore(bytes).map_err(|e| e.to_string())
    })
}

/// Frees a buffer from [`emu_snapshot`]. Exactly the pointer and length it returned, once, on the same thread; anything
/// else (null, double free, wrong length, foreign pointer) is refused with an error status and frees nothing.
///
/// # Safety
/// `buf` must be null or a pointer returned by `emu_snapshot`; the registry refuses the stale ones.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_free(buf: *mut u8, len: usize) -> i32 {
    let known = BUFFERS.with(|b| {
        let mut map = b.borrow_mut();
        match map.get(&(buf as usize)) {
            Some(&n) if n == len => map.remove(&(buf as usize)).is_some(),
            _ => false,
        }
    });
    if !known {
        return fail("emu_free: unknown, already freed or wrong-length buffer");
    }
    // SAFETY: the registry held (buf, len), so it is the boxed slice `emu_snapshot` leaked, removed exactly once.
    drop(unsafe { Box::from_raw(std::ptr::slice_from_raw_parts_mut(buf, len)) });
    EMU_OK
}
