//! Register learn mode over the C ABI (appended to ABI 5: no version bump, Python probes with `hasattr`).
//!
//! `emu_load_flash_learn` builds a machine with an empty strict table in learn mode;
//! `emu_learn_mode` tells which mode the loaded machine is in; `emu_learned_read` returns the table with `assumed_zero`
//! merged from the read-before-write note; `emu_used_read` returns every register touched with its access.
//! Tables follow the convention (`*count` is the total, a smaller `cap` is `EMU_ERR`).

use crate::getters::{EMU_TABLE_ASSUMED_ZERO, EMU_TABLE_READ, EMU_TABLE_WRITE, EmuTableRow};
use crate::handle::{EmuHandle, call, in_slice, put, with_machine};
use crate::watch::copy_table;
use emu_machine::Machine;

/// One register touched by the run: its address and `EMU_TABLE_READ | EMU_TABLE_WRITE` bits. 8 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuUsedRow {
    /// Register byte address.
    pub address: u32,
    /// `EMU_TABLE_READ` and/or `EMU_TABLE_WRITE`.
    pub flags: u32,
}

fn name8(text: &str) -> [u8; 8] {
    let mut out = [0u8; 8];
    out.iter_mut().zip(text.bytes()).for_each(|(slot, b)| *slot = b);
    out
}

/// As `emu_load_flash`, but in register learn mode with an empty strict table: an access the table, the documented
/// ranges and the rules do not allow is recorded and the run goes on. Replaces any machine already loaded.
///
/// # Safety
/// `h` must be a live handle and `data` must point to `len` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_load_flash_learn(h: *mut EmuHandle, data: *const u8, len: usize) -> i32 {
    call(h, |handle| {
        // SAFETY: the caller guarantees `data` points to `len` readable bytes; null is rejected inside.
        let image = unsafe { in_slice(data, len) }?;
        let machine = Machine::with_learning(image).map_err(|e| e.to_string())?;
        handle.machine = Some(machine);
        handle.eeprom = false;
        handle.hooks.clear();
        Ok(())
    })
}

/// Stores 1 in `*on` if the loaded machine is in learn mode, else 0.
///
/// # Safety
/// `h` must be a handle pointer; `on` a writable `u32`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_learn_mode(h: *mut EmuHandle, on: *mut u32) -> i32 {
    with_machine(h, |m| {
        // SAFETY: as this function's contract.
        unsafe { put(on, u32::from(m.is_learning())) }
    })
}

/// The strict table with `EMU_TABLE_ASSUMED_ZERO` set for every register read before anything wrote it (the rows the
/// `registers.json` writer dumps), ascending by address.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_learned_read(
    h: *mut EmuHandle,
    out: *mut EmuTableRow,
    cap: usize,
    count: *mut usize,
) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuTableRow> = m
            .learned_rows()
            .iter()
            .map(|r| EmuTableRow {
                address: r.address,
                flags: (u32::from(r.read) * EMU_TABLE_READ)
                    | (u32::from(r.write) * EMU_TABLE_WRITE)
                    | (u32::from(r.assumed_zero) * EMU_TABLE_ASSUMED_ZERO),
                phase: name8(&r.phase),
            })
            .collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// Every register touched so far with its access bits, ascending.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_used_read(h: *mut EmuHandle, out: *mut EmuUsedRow, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuUsedRow> = m
            .used_registers()
            .into_iter()
            .map(|(address, r, w)| EmuUsedRow {
                address,
                flags: (u32::from(r) * EMU_TABLE_READ) | (u32::from(w) * EMU_TABLE_WRITE),
            })
            .collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}
