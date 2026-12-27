//! `emu_call`: run one function of the firmware with arguments and get its result and why it stopped.

use crate::handle::{EmuHandle, in_slice, put, with_machine};
use emu_core::EmuError;
use emu_machine::Machine;

/// `emu_call` stop reason: the function returned (the pc reached the link sentinel). The result is in `out_ret` (r11).
pub const EMU_CALL_RETURNED: u32 = 0;
/// `emu_call` stop reason: the pc reached one of the caller's stop addresses.
pub const EMU_CALL_STOP_ADDRESS: u32 = 1;
/// `emu_call` stop reason: a hook returned the stop action.
pub const EMU_CALL_HOOK_STOP: u32 = 2;
/// `emu_call` stop reason: `limit` instructions passed without a stop (the status is still `EMU_OK`; the machine stays
/// where it stopped).
pub const EMU_CALL_LIMIT: u32 = 3;

/// Calls the function at `addr` as firmware would: r3.. = `args[0..nargs]` (at most 6), r9 (link) set to a sentinel,
/// pc = `addr`; runs until the function returns, the pc is one of `stops[0..nstops]`, a hook stops, or `limit`
/// instructions pass. Stop addresses are tested where a block starts (as the Python `Cpu.run`): a stop in the middle of
/// straight-line code is not seen unless a hook there splits the block. `*out_ret` receives r11 and `*out_reason` one of `EMU_CALL_*`. A real fault (bad access, strict
/// stop, assert) is `EMU_ERR` and the outputs are not written. Registers and memory stay as the function left them.
/// Refused while any library call is running on the thread (from a hook or callback).
///
/// # Safety
/// `h` must be a handle pointer; `args` and `stops` must point to `nargs` / `nstops` readable u32 (or be null with 0);
/// `out_ret` and `out_reason` must be writable (an error status if null).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_call(
    h: *mut EmuHandle,
    addr: u32,
    args: *const u32,
    nargs: usize,
    stops: *const u32,
    nstops: usize,
    limit: u64,
    out_ret: *mut u32,
    out_reason: *mut u32,
) -> i32 {
    with_machine(h, |m| {
        if out_ret.is_null() || out_reason.is_null() {
            return Err("null out-pointer".into());
        }
        // SAFETY: the caller guarantees both lists are readable for their lengths; null is rejected inside.
        let (args, stops) = unsafe { (in_slice(args, nargs)?, in_slice(stops, nstops)?) };
        let start = m.cpu.icount;
        let reason = match m.call(addr, args, stops, limit) {
            Ok(pc) if pc == Machine::CALL_RETURN => EMU_CALL_RETURNED,
            Ok(pc) if stops.contains(&pc) => EMU_CALL_STOP_ADDRESS,
            Ok(_) => EMU_CALL_HOOK_STOP,
            Err(EmuError::Stuck(_)) if m.cpu.icount > start.saturating_add(limit) => EMU_CALL_LIMIT,
            Err(e) => return Err(e.to_string()),
        };
        // SAFETY: both pointers were checked non-null and the caller guarantees they are writable.
        unsafe {
            put(out_ret, m.cpu.r[11])?;
            put(out_reason, reason)
        }
    })
}
