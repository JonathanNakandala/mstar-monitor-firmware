//! Single instruction steps and instruction-level watch stops (gdb gaps; appended to ABI 5, no bump).

use crate::handle::{EmuHandle, put, with_machine};

/// One pass of the run loop with a block limit of 1 (`Machine::step_insn`): the due tick event, the machine hook or
/// hooks at the pc (a stand-in redirects and the step goes on at the target), then exactly one instruction. `*ran` (a null
/// pointer is an error status) receives 1 when the instruction ran and 0 when a caller hook stopped the run
/// before it. The result of a watch that matched is read with `emu_watch_stop` as after any run.
///
/// # Safety
/// `h` must be a handle pointer; `ran` must be writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_step_insn(h: *mut EmuHandle, ran: *mut u32) -> i32 {
    with_machine(h, |m| {
        let ran_one = m.step_insn().map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `ran` is null or writable.
        unsafe { put(ran, u32::from(ran_one)) }
    })
}

/// Instruction-level watch stops on (`on != 0`) or off (default). On: a stop watch ends its block right after the
/// accessing instruction instead of at the end of the block (the trajectory of the run is otherwise unchanged; the hit
/// keeps the block-start pc). Hits made by the tick handler stay block-granular. See `Machine::set_exact_watch_stop`.
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_watch_exact(h: *mut EmuHandle, on: u32) -> i32 {
    with_machine(h, |m| {
        m.set_exact_watch_stop(on != 0);
        Ok(())
    })
}
