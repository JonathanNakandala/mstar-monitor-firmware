//! `emu8051_*` state access: scalar fields, memory spaces and single steps. See `cpu8051.rs` for the handle rules.

// Every slice below is bounds-checked first (`check`, `min` with the length, fixed-size arrays), so indexing cannot fail.
#![allow(clippy::indexing_slicing)]

use crate::cpu8051::{Emu8051, call};
use crate::handle::{in_slice, out_slice, put};
use emu_bus::Region;
use emu_core::Width;

/// `emu8051_get`/`emu8051_set` field: program counter.
pub const EMU8051_PC: u32 = 0;
/// Instructions executed.
pub const EMU8051_ICOUNT: u32 = 1;
/// 1 while an interrupt is in service.
pub const EMU8051_IN_SERVICE: u32 = 2;
/// The selected code bank (set: select it directly).
pub const EMU8051_BANK: u32 = 3;
/// The highest SP seen after an instruction run by `emu8051_run` or `emu8051_step` (set: reset it).
pub const EMU8051_MAX_SP: u32 = 4;
/// Get only: events in the log.
pub const EMU8051_EVENTS: u32 = 5;
/// Get only: number of code banks. Set: the XDATA address whose write selects the bank (default 0x1019).
pub const EMU8051_BANKS: u32 = 6;

/// Memory space for `emu8051_read`/`emu8051_write`: internal RAM, address 0..0xFF.
pub const EMU8051_IRAM: u32 = 0;
/// SFR file, address 0x80..0xFF (stored values; no peripheral side effects).
pub const EMU8051_SFR: u32 = 1;
/// XDATA, address 0..0xFFFF, straight to the memory (no model, no event).
pub const EMU8051_XDATA: u32 = 2;
/// Code of the selected bank, read only.
pub const EMU8051_CODE: u32 = 3;

/// Reads a scalar field.
///
/// # Safety
/// `h` must be a handle pointer and `out` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_get(h: *mut Emu8051, field: u32, out: *mut u64) -> i32 {
    call(h, |e| {
        let v = match field {
            EMU8051_PC => u64::from(e.cpu.pc),
            EMU8051_ICOUNT => e.cpu.icount,
            EMU8051_IN_SERVICE => u64::from(e.cpu.in_service),
            EMU8051_BANK => e.cpu.code().active() as u64,
            EMU8051_MAX_SP => u64::from(e.max_sp),
            EMU8051_EVENTS => e.shared.borrow().events.len() as u64,
            EMU8051_BANKS => e.cpu.code().len() as u64,
            _ => return Err(format!("emu8051_get: unknown field {field}")),
        };
        // SAFETY: per the contract.
        unsafe { put(out, v) }
    })
}

/// Writes a scalar field (pc, icount, `in_service`, bank, `max_sp`, bank register address).
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_set(h: *mut Emu8051, field: u32, value: u64) -> i32 {
    call(h, |e| {
        match field {
            EMU8051_PC => e.cpu.pc = u16::try_from(value).map_err(|_| "pc above 0xFFFF")?,
            EMU8051_ICOUNT => e.cpu.icount = value,
            EMU8051_IN_SERVICE => e.cpu.in_service = value != 0,
            EMU8051_BANK => {
                if !e.cpu.select_bank(usize::try_from(value).unwrap_or(usize::MAX)) {
                    return Err(format!("no code bank {value}"));
                }
            }
            EMU8051_MAX_SP => e.max_sp = value as u8,
            EMU8051_BANKS => e.cpu.set_bank_register(u16::try_from(value).map_err(|_| "bank register above 0xFFFF")?),
            _ => return Err(format!("emu8051_set: unknown field {field}")),
        }
        Ok(())
    })
}

fn check(space: u32, addr: u32, len: usize) -> Result<(), String> {
    let (lo, hi) = match space {
        EMU8051_IRAM => (0, 0x100),
        EMU8051_SFR => (0x80, 0x100),
        EMU8051_XDATA | EMU8051_CODE => (0, 0x1_0000),
        _ => return Err(format!("unknown 8051 memory space {space}")),
    };
    if addr < lo || addr as usize + len > hi {
        return Err(format!("space {space}: {len} bytes at {addr:#x} is outside {lo:#x}..{hi:#x}"));
    }
    Ok(())
}

/// Reads `len` bytes of a memory space at `addr` without side effects.
///
/// # Safety
/// `h` must be a handle pointer; `out` must have `len` writable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_read(h: *mut Emu8051, space: u32, addr: u32, out: *mut u8, len: usize) -> i32 {
    call(h, |e| {
        check(space, addr, len)?;
        // SAFETY: per the contract.
        let dst = unsafe { out_slice(out, len) }?;
        let a = addr as usize;
        match space {
            EMU8051_IRAM => dst.copy_from_slice(&e.cpu.iram[a..a + len]),
            EMU8051_SFR => dst.copy_from_slice(&e.cpu.sfr[a - 0x80..a - 0x80 + len]),
            EMU8051_XDATA => {
                let mut s = e.shared.borrow_mut();
                let ram = s.ram.as_mut().ok_or("no XDATA")?;
                for (i, d) in dst.iter_mut().enumerate() {
                    *d = ram.read((a + i) as u32, Width::Byte).map_err(|x| x.to_string())? as u8;
                }
            }
            _ => {
                for (i, d) in dst.iter_mut().enumerate() {
                    *d = e.cpu.code().byte(a + i);
                }
            }
        }
        Ok(())
    })
}

/// Writes `len` bytes into internal RAM, the SFR file or XDATA (not code). A poke: no model call, no event, no
/// `iram_written` mark, no peripheral or bank side effect.
///
/// # Safety
/// `h` must be a handle pointer; `data` must have `len` readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_write(h: *mut Emu8051, space: u32, addr: u32, data: *const u8, len: usize) -> i32 {
    call(h, |e| {
        if space == EMU8051_CODE {
            return Err("the code space is read only".into());
        }
        check(space, addr, len)?;
        // SAFETY: per the contract.
        let src = unsafe { in_slice(data, len) }?;
        let a = addr as usize;
        match space {
            EMU8051_IRAM => e.cpu.iram[a..a + len].copy_from_slice(src),
            EMU8051_SFR => e.cpu.sfr[a - 0x80..a - 0x80 + len].copy_from_slice(src),
            _ => {
                let mut s = e.shared.borrow_mut();
                let ram = s.ram.as_mut().ok_or("no XDATA")?;
                for (i, b) in src.iter().enumerate() {
                    ram.write((a + i) as u32, Width::Byte, u32::from(*b)).map_err(|x| x.to_string())?;
                }
            }
        }
        Ok(())
    })
}

/// Executes one instruction (no timer tick).
///
/// # Safety
/// `h` must be a handle pointer.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_step(h: *mut Emu8051) -> i32 {
    call(h, |e| {
        let r = e.cpu.step();
        e.max_sp = e.max_sp.max(e.cpu.sfr[1]);
        r.map_err(|x| x.to_string())
    })
}
