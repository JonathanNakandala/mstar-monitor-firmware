//! `emu_register_callback`: a caller-provided device on a range of the hardware register space.
//!
//! The library calls back into the caller while a run is in progress, so two rules keep it sound:
//!
//! * **No re-entry.** While any library call is running on a thread, every other library call on that thread is
//!   refused with `EMU_ERR` before a reference to the handle is made (see `handle::call`). A callback therefore
//!   cannot reach the handle that is running it (it would alias the `&mut` that `call` holds).
//! * **No unwinding.** The callback type is `extern "C"`: an unwind out of it aborts the process, so the caller must
//!   catch its own errors.
//!
//! Callback devices are build configuration, like hooks: snapshots do not hold them, and replacing the machine
//! (`emu_load_flash`) drops them.

use crate::handle::{EmuHandle, call};
use emu_bus::MmioPort;
use emu_bus::map::{MMIO, MMIO_SIZE};
use emu_core::{EmuError, EmuResult};
use std::ffi::c_void;

/// The device function: serve one access of `size` bytes (1, 2 or 4) at the absolute address `addr`.
///
/// For a read (`is_write` 0) store the value through `value`; for a write (`is_write` 1) `*value` holds the value to
/// store. Return 0 for success; any other value stops the run with an error naming the address.
pub type EmuMmioFn =
    unsafe extern "C" fn(ctx: *mut c_void, addr: u32, size: u32, is_write: i32, value: *mut u32) -> i32;

struct CallbackPort {
    base: u32,
    size: u32,
    function: EmuMmioFn,
    ctx: *mut c_void,
}

impl CallbackPort {
    fn call(&self, addr: u32, size: u32, is_write: bool, value: u32) -> EmuResult<u32> {
        let mut slot = value;
        // SAFETY: `function` and `ctx` were given to `emu_register_callback`, whose contract is that the function is
        // callable with this context until the handle is destroyed; `slot` is a live, writable u32 for the call.
        let status = unsafe { (self.function)(self.ctx, addr, size, i32::from(is_write), &raw mut slot) };
        if status == 0 {
            Ok(slot)
        } else {
            let verb = if is_write { "write" } else { "read" };
            Err(EmuError::InvalidArgument(format!(
                "callback device refused the {size}-byte {verb} at {addr:#010x} (status {status})"
            )))
        }
    }
}

impl MmioPort for CallbackPort {
    fn owns(&self, addr: u32) -> bool {
        addr >= self.base && addr - self.base < self.size
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let value = self.call(addr, size, false, 0)?;
        Ok(if size >= 4 { value } else { value & ((1u32 << (8 * size)) - 1) })
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.call(addr, size, true, value).map(|_| ())
    }

    fn removable(&self) -> bool {
        true
    }
}

/// Puts a device served by `function` on `[base, base + size)` of the register space (0xa0000000 + 16 MiB). The first
/// port that owns an address serves it, before the strict table and the latch. `function` and `ctx` stay in use until
/// the handle is destroyed or another flash image is loaded; no call of the library may be made from inside it.
///
/// # Safety
/// `h` must be a handle pointer; `function` must be a valid function that does not unwind and tolerates being called
/// from the thread that owns the handle with `ctx`; whatever `ctx` points to must stay valid for as long as the device
/// is registered.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_register_callback(
    h: *mut EmuHandle,
    base: u32,
    size: u32,
    function: Option<EmuMmioFn>,
    ctx: *mut c_void,
) -> i32 {
    call(h, |handle| {
        let function = function.ok_or("null callback function")?;
        let space = MMIO.get()..MMIO.get() + MMIO_SIZE;
        let end = u64::from(base) + u64::from(size);
        if size == 0 || base < space.start || end > u64::from(space.end) {
            return Err(format!(
                "the range {base:#x}+{size:#x} is not inside the register space {:#x}..{:#x}",
                space.start, space.end
            ));
        }
        handle.machine()?.add_port(Box::new(CallbackPort { base, size, function, ctx }));
        Ok(())
    })
}

/// Takes off every callback device (`emu_register_callback`); `*removed` (if not null) receives how many. The machine's
/// own devices stay. The caller may then free what the callbacks' `ctx` pointed to.
///
/// # Safety
/// `h` must be a handle pointer; `removed` must be null or writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_unregister_callbacks(h: *mut EmuHandle, removed: *mut u32) -> i32 {
    call(h, |handle| {
        let n = handle.machine()?.remove_caller_ports();
        if removed.is_null() {
            return Ok(());
        }
        // SAFETY: checked non-null; the caller guarantees it is writable.
        unsafe { crate::handle::put(removed, u32::try_from(n).unwrap_or(u32::MAX)) }
    })
}
