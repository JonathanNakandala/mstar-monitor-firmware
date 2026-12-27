//! The comparable state with a fixed `#[repr(C)]` layout, plus the two variable-length tables.

use crate::handle::{EmuHandle, out_slice, put, with_machine};
use crate::run::phase_code;

/// Layout version of [`EmuStateFields`]. Appending a field at the end or changing any existing one bumps this AND
/// `emu_core::ABI_VERSION`; the caller sets `size` and `version` and the library refuses a mismatch.
pub const EMU_STATE_FIELDS_VERSION: u32 = 1;
/// `flags` bit 0: compute `dram_sha256` (hashing 256 MiB takes a moment).
pub const EMU_FIELDS_DRAM: u32 = 1;
/// `flags` bit 1: compute `sram_sha256`.
pub const EMU_FIELDS_SRAM: u32 = 2;

/// `emu_core::StateFields` plus the machine's phase and flash-window switch. Little-endian, no padding (size asserted).
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct EmuStateFields {
    /// In: `size_of::<EmuStateFields>()` as the caller knows it.
    pub size: u32,
    /// In: [`EMU_STATE_FIELDS_VERSION`] as the caller knows it.
    pub version: u32,
    /// In: which digests to compute (`EMU_FIELDS_*`).
    pub flags: u32,
    /// Out: which digests were computed (a skipped digest is all zero).
    pub computed: u32,
    /// Program counter.
    pub pc: u32,
    /// Boot phase: 0 stage 1, 1 stage 2, 2 prefix, 3 application.
    pub phase: u32,
    /// 1 while 0..16 MiB is flash (before the loader remaps it).
    pub xip: u32,
    /// The three flag bytes plus one zero byte.
    pub f: [u8; 4],
    /// Instructions executed.
    pub icount: u64,
    /// Ticks delivered.
    pub interrupts: u64,
    /// Stock delay routines skipped.
    pub skipped_delays: u64,
    /// Distinct executed (address, raw) pairs.
    pub executed_len: u64,
    /// Entries `emu_read_sprs` will return.
    pub sprs_len: u32,
    /// Entries `emu_read_latch` will return.
    pub latch_len: u32,
    /// r0..r31.
    pub r: [u32; 32],
    /// SHA-256 of the DRAM image.
    pub dram_sha256: [u8; 32],
    /// SHA-256 of the SRAM.
    pub sram_sha256: [u8; 32],
}

/// One SPR value.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuSprEntry {
    /// SPR number.
    pub number: u32,
    /// Value.
    pub value: u32,
}

/// One plain-latch byte (`Bus.latch`; the XC sub-bank is in bits 32.. of `address`).
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuLatchEntry {
    /// Key.
    pub address: u64,
    /// Byte value.
    pub value: u8,
    /// Zero.
    pub pad: [u8; 7],
}

const _: () = assert!(size_of::<EmuStateFields>() == 264);
const _: () = assert!(align_of::<EmuStateFields>() == 8);
const _: () = assert!(size_of::<EmuSprEntry>() == 8);
const _: () = assert!(size_of::<EmuLatchEntry>() == 16);

/// Fills `*out` (caller sets `size`, `version`, `flags`). Error status on a size or version mismatch.
///
/// # Safety
/// `h` must be a handle pointer; `out` must be null (error) or point to a writable, initialised `EmuStateFields`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_state_fields(h: *mut EmuHandle, out: *mut EmuStateFields) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `out` is null or points to a writable, initialised struct; `as_mut` handles null.
        let slot = unsafe { out.as_mut() }.ok_or("null out-pointer")?;
        if slot.size as usize != size_of::<EmuStateFields>() || slot.version != EMU_STATE_FIELDS_VERSION {
            return Err(format!(
                "state-fields layout mismatch: caller size {} version {}, library size {} version {EMU_STATE_FIELDS_VERSION}",
                slot.size,
                slot.version,
                size_of::<EmuStateFields>()
            ));
        }
        let s = m.state_fields_with(slot.flags & EMU_FIELDS_DRAM != 0, slot.flags & EMU_FIELDS_SRAM != 0);
        *slot = EmuStateFields {
            size: slot.size,
            version: slot.version,
            flags: slot.flags,
            computed: slot.flags & (EMU_FIELDS_DRAM | EMU_FIELDS_SRAM),
            pc: s.pc,
            phase: phase_code(m.phase()),
            xip: u32::from(m.xip()),
            f: [s.f[0], s.f[1], s.f[2], 0],
            icount: s.icount,
            interrupts: s.interrupts,
            skipped_delays: s.skipped_delays,
            executed_len: s.executed_len,
            sprs_len: u32::try_from(s.sprs.len()).unwrap_or(u32::MAX),
            latch_len: u32::try_from(s.latch.len()).unwrap_or(u32::MAX),
            r: s.r,
            dram_sha256: s.dram_sha256,
            sram_sha256: s.sram_sha256,
        };
        Ok(())
    })
}

/// Copies up to `cap` SPR entries (sorted by number) into `out`; `*count` receives the total. A `cap` below the total is an
/// error with `*count` still set, so the caller can size the buffer (call with `cap == 0` and a null `out` to ask).
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`); `count` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_read_sprs(h: *mut EmuHandle, out: *mut EmuSprEntry, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let sprs = m.state_fields_with(false, false).sprs;
        // SAFETY: the caller guarantees `count` is null or writable.
        unsafe { put(count, sprs.len()) }?;
        // SAFETY: the caller guarantees `out` points to `cap` writable entries; null is rejected inside.
        let dest = unsafe { out_slice(out, cap) }?;
        if cap < sprs.len() {
            return Err(format!("SPR buffer holds {cap}, {} needed", sprs.len()));
        }
        for (slot, (number, value)) in dest.iter_mut().zip(sprs) {
            *slot = EmuSprEntry { number: u32::from(number), value };
        }
        Ok(())
    })
}

/// As [`emu_read_sprs`] for the plain-latch bytes, sorted by key.
///
/// # Safety
/// As [`emu_read_sprs`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_read_latch(
    h: *mut EmuHandle,
    out: *mut EmuLatchEntry,
    cap: usize,
    count: *mut usize,
) -> i32 {
    with_machine(h, |m| {
        let latch = m.state_fields_with(false, false).latch;
        // SAFETY: the caller guarantees `count` is null or writable.
        unsafe { put(count, latch.len()) }?;
        // SAFETY: the caller guarantees `out` points to `cap` writable entries; null is rejected inside.
        let dest = unsafe { out_slice(out, cap) }?;
        if cap < latch.len() {
            return Err(format!("latch buffer holds {cap}, {} needed", latch.len()));
        }
        for (slot, (address, value)) in dest.iter_mut().zip(latch) {
            *slot = EmuLatchEntry { address, value, pad: [0; 7] };
        }
        Ok(())
    })
}
