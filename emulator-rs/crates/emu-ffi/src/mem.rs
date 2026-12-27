//! Side-effect-free reads: memory and the register file of the core.

use crate::handle::{EmuHandle, out_slice, with_machine};

/// Largest single `emu_read_mem` (a guard against an allocation the caller did not mean).
pub const EMU_MAX_READ: usize = 1 << 28;
/// `u32` slots `emu_read_regs` writes: r0..r31, then pc.
pub const EMU_REGS_LEN: usize = 33;

/// Reads `len` bytes at `addr` without side effects (register space is refused) into `buf`.
///
/// # Safety
/// `h` must be a handle pointer; `buf` must point to `len` writable bytes (or be null with `len == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_read_mem(h: *mut EmuHandle, addr: u32, buf: *mut u8, len: usize) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `buf` points to `len` writable bytes; null is rejected inside.
        let out = unsafe { out_slice(buf, len) }?;
        if len > EMU_MAX_READ {
            return Err(format!("read of {len} bytes exceeds the {EMU_MAX_READ} limit"));
        }
        let bytes = m.read_memory(addr, len).map_err(|e| e.to_string())?;
        out.copy_from_slice(&bytes);
        Ok(())
    })
}

/// Writes r0..r31 then pc into `out[0..33]`; `len` must be at least [`EMU_REGS_LEN`] (extra slots are untouched).
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `len` writable u32.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_read_regs(h: *mut EmuHandle, out: *mut u32, len: usize) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `out` points to `len` writable u32; null is rejected inside.
        let slots = unsafe { out_slice(out, len) }?;
        let (Some((regs, rest)), true) = (slots.split_first_chunk_mut::<32>(), len >= EMU_REGS_LEN) else {
            return Err(format!("register buffer holds {len} words, {EMU_REGS_LEN} needed"));
        };
        regs.copy_from_slice(&m.cpu.r);
        if let Some(pc) = rest.first_mut() {
            *pc = m.cpu.pc;
        }
        Ok(())
    })
}
