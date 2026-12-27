//! ABI 4 writes: memory through the bus, the register file, the pc and SPRs.

use crate::handle::{EmuHandle, in_slice, with_machine};
use crate::mem::EMU_REGS_LEN;
use emu_core::Spr;

/// Largest single `emu_write_mem` (the same guard as `EMU_MAX_READ`).
pub const EMU_MAX_WRITE: usize = 1 << 28;

/// Writes `len` bytes from `buf` to `addr` through the bus, byte by byte: strict register rules and the read-only flash
/// apply as for a firmware store. On an error the bytes before the failing one stay written.
///
/// # Safety
/// `h` must be a handle pointer; `buf` must point to `len` readable bytes (or be null with `len == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_write_mem(h: *mut EmuHandle, addr: u32, buf: *const u8, len: usize) -> i32 {
    with_machine(h, |m| {
        if len > EMU_MAX_WRITE {
            return Err(format!("write of {len} bytes exceeds the {EMU_MAX_WRITE} limit"));
        }
        // SAFETY: the caller guarantees `buf` points to `len` readable bytes; null is rejected inside.
        let data = unsafe { in_slice(buf, len) }?;
        m.write_memory(addr, data).map_err(|e| e.to_string())
    })
}

/// Sets r0..r31 from `regs[0..32]`; if `len` is [`EMU_REGS_LEN`] (33) `regs[32]` sets the pc too (the layout of
/// `emu_read_regs`). `len` must be 32 or 33. Flags, SPRs and the instruction count are untouched.
///
/// # Safety
/// `h` must be a handle pointer; `regs` must point to `len` readable u32.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_write_regs(h: *mut EmuHandle, regs: *const u32, len: usize) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `regs` points to `len` readable u32; null is rejected inside.
        let slots = unsafe { in_slice(regs, len) }?;
        let (Some((r, rest)), true) = (slots.split_first_chunk::<32>(), len == 32 || len == EMU_REGS_LEN) else {
            return Err(format!("register buffer holds {len} words, 32 or {EMU_REGS_LEN} needed"));
        };
        m.set_registers(r, rest.first().copied());
        Ok(())
    })
}

/// Sets the program counter. The next run starts there (the stop test does not count the starting pc).
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_set_pc(h: *mut EmuHandle, pc: u32) -> i32 {
    with_machine(h, |m| {
        m.cpu.pc = pc;
        Ok(())
    })
}

/// `mtspr`: writes SPR `number` (the assumption table applies: an SPR outside it is an error and nothing changes).
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_write_spr(h: *mut EmuHandle, number: u32, value: u32) -> i32 {
    with_machine(h, |m| {
        let number = u16::try_from(number).map_err(|_| format!("SPR number {number:#x} does not fit 16 bits"))?;
        m.cpu.set_spr(Spr(number), value).map_err(|e| e.to_string())
    })
}

/// Adds SPR `number` to the assumption table for this machine: `mfspr` and `mtspr` of it
/// then work instead of raising `UnknownRegister`, and `emu_write_spr` accepts it. Appended to ABI 5.
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_spr_allow(h: *mut EmuHandle, number: u32) -> i32 {
    with_machine(h, |m| {
        let number = u16::try_from(number).map_err(|_| format!("SPR number {number:#x} does not fit 16 bits"))?;
        m.cpu.sprs.allow(number);
        Ok(())
    })
}
