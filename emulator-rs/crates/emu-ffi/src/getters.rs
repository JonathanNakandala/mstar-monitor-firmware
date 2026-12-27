//! Getters for what the machine records and the tables it keeps (ABI 5): the flash-read log, the phase
//! milestones, the executed `(address, raw)` pairs, the strict register table and its add and remove.
//!
//! Every table read follows the SPR convention (`*count` is the total, a smaller `cap` is `EMU_ERR`, `cap == 0` with a
//! null buffer asks the size). Records are `#[repr(C)]` and mirrored in the reference emulator's `abi`.

use crate::handle::{EmuHandle, put, with_machine};
use crate::watch::copy_table;
use std::ffi::{CStr, c_char};

/// `EmuTableRow.flags` bit: loads allowed.
pub const EMU_TABLE_READ: u32 = 1;
/// `EmuTableRow.flags` bit: stores allowed.
pub const EMU_TABLE_WRITE: u32 = 2;
/// `EmuTableRow.flags` bit: read before written (`assumed_zero`).
pub const EMU_TABLE_ASSUMED_ZERO: u32 = 4;

/// One call of the flash-read routine: its first three arguments (r3, r4, r5). 12 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuFlashRead {
    /// r3 (the flash offset the stub asked for).
    pub r3: u32,
    /// r4.
    pub r4: u32,
    /// r5.
    pub r5: u32,
}

/// A phase entered: its name (NUL padded) and the instruction count at entry. 16 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuMilestone {
    /// `icount` when the phase was entered.
    pub icount: u64,
    /// "stage1", "stage2", "prefix", "app".
    pub name: [u8; 8],
}

/// An executed instruction: address, raw bytes left aligned (`raw.to_be_bytes()[..len]` is the code) and length. 12 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuExecKey {
    /// Address.
    pub address: u32,
    /// Raw instruction bytes, first byte in the high byte (unused low bytes zero).
    pub raw: u32,
    /// Length in bytes.
    pub len: u8,
    /// Zero.
    pub pad: [u8; 3],
}

/// One row of the strict register table. 16 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuTableRow {
    /// Register byte address.
    pub address: u32,
    /// `EMU_TABLE_*` bits.
    pub flags: u32,
    /// The phase that first touched it ("host" for a host-added entry), NUL padded, cut at 8 bytes.
    pub phase: [u8; 8],
}

fn name8(text: &str) -> [u8; 8] {
    let mut out = [0u8; 8];
    out.iter_mut().zip(text.bytes()).for_each(|(slot, b)| *slot = b);
    out
}

/// The calls of the flash-read routine so far, in order.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_flash_reads(
    h: *mut EmuHandle,
    out: *mut EmuFlashRead,
    cap: usize,
    count: *mut usize,
) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuFlashRead> =
            m.flash_reads().into_iter().map(|(r3, r4, r5)| EmuFlashRead { r3, r4, r5 }).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// The phases entered with the instruction count at entry, starting with stage1 at 0.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_milestones(
    h: *mut EmuHandle,
    out: *mut EmuMilestone,
    cap: usize,
    count: *mut usize,
) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuMilestone> =
            m.milestones().iter().map(|(name, icount)| EmuMilestone { icount: *icount, name: name8(name) }).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// The executed instructions, sorted.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_executed_keys(
    h: *mut EmuHandle,
    out: *mut EmuExecKey,
    cap: usize,
    count: *mut usize,
) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuExecKey> = m
            .executed_keys()
            .into_iter()
            .map(|(address, raw, len)| EmuExecKey { address, raw, len, pad: [0; 3] })
            .collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// One line of the DMA engine's log. 16 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuDmaEntry {
    /// 0 withheld, 1 copy, 2 crc.
    pub kind: u32,
    /// Source (for a crc: the start).
    pub source: u32,
    /// Destination (for a crc: the result).
    pub destination: u32,
    /// Length.
    pub length: u32,
}

/// The DMA engine's log, in order.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_dma_log(h: *mut EmuHandle, out: *mut EmuDmaEntry, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuDmaEntry> = m
            .dma_log()
            .into_iter()
            .map(|(kind, source, destination, length)| EmuDmaEntry {
                kind: u32::from(kind),
                source,
                destination,
                length,
            })
            .collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// One wild-read address: allowed (`emu_wild_allowed`, `count` 0) or read `count` times (`emu_wild_reads`). 8 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuWild {
    /// The address.
    pub address: u32,
    /// How many times it was read.
    pub count: u32,
}

/// The addresses a load may read although no region is there.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_wild_allowed(h: *mut EmuHandle, out: *mut EmuWild, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuWild> = m.wild_allowed().into_iter().map(|address| EmuWild { address, count: 0 }).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// How many times each allowed wild address was read.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_wild_reads(h: *mut EmuHandle, out: *mut EmuWild, cap: usize, count: *mut usize) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuWild> =
            m.wild_reads().into_iter().map(|(address, count)| EmuWild { address, count }).collect();
        // SAFETY: as this function's contract.
        unsafe { copy_table(&rows, out, cap, count) }
    })
}

/// The strict register table, ascending by address; documented ranges are not rows.
///
/// # Safety
/// `h` must be a handle pointer; `out` must point to `cap` writable entries (or be null with `cap == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_table_read(
    h: *mut EmuHandle,
    out: *mut EmuTableRow,
    cap: usize,
    count: *mut usize,
) -> i32 {
    with_machine(h, |m| {
        let rows: Vec<EmuTableRow> = m
            .table_rows()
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

/// "r", "w" or "rw" from `EMU_TABLE_READ | EMU_TABLE_WRITE` bits.
pub(crate) fn access_text(access: u32) -> Result<&'static str, String> {
    match access & (EMU_TABLE_READ | EMU_TABLE_WRITE) {
        1 => Ok("r"),
        2 => Ok("w"),
        3 => Ok("rw"),
        _ => Err(format!("access {access:#x} names neither read nor write")),
    }
}

/// A phase text from the caller: NUL-terminated UTF-8.
///
/// # Safety
/// `phase` must be null or a NUL-terminated string.
pub(crate) unsafe fn phase_text<'a>(phase: *const c_char) -> Result<&'a str, String> {
    if phase.is_null() {
        return Err("null phase text".into());
    }
    // SAFETY: non-null and NUL-terminated per this function's contract.
    unsafe { CStr::from_ptr(phase) }.to_str().map_err(|_| "phase text is not UTF-8".to_string())
}

/// Adds a table entry unless there is one at `address` (`*added` = 1 if added). `access` is `EMU_TABLE_READ | WRITE`.
///
/// # Safety
/// `h` must be a handle pointer; `phase` a NUL-terminated string; `added` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_table_add(
    h: *mut EmuHandle,
    address: u32,
    access: u32,
    phase: *const c_char,
    added: *mut u32,
) -> i32 {
    with_machine(h, |m| {
        // SAFETY: the caller guarantees `phase` is a NUL-terminated string (null is rejected inside).
        let phase = unsafe { phase_text(phase) }?;
        let was = m.table_add_if_absent(address, access_text(access)?, phase).map_err(|e| e.to_string())?;
        // SAFETY: the caller guarantees `added` is writable (null is rejected inside).
        unsafe { put(added, u32::from(was)) }
    })
}

/// Removes the entry at `address` (`*had` = 1 if there was one).
///
/// # Safety
/// `h` must be a handle pointer; `had` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_table_remove(h: *mut EmuHandle, address: u32, had: *mut u32) -> i32 {
    with_machine(h, |m| {
        let was = m.table_remove(address);
        // SAFETY: the caller guarantees `had` is writable (null is rejected inside).
        unsafe { put(had, u32::from(was)) }
    })
}
