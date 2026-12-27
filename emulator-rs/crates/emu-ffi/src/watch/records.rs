//! The `#[repr(C)]` records of the observer functions and the conversions from the machine's types.

use emu_machine::{TraceRec, WatchHit};

/// `emu_watch_add` kind bit: loads.
pub const EMU_WATCH_READ: u32 = 1;
/// `emu_watch_add` kind bit: stores.
pub const EMU_WATCH_WRITE: u32 = 2;
/// `emu_watch_add` action: record and go on.
pub const EMU_WATCH_LOG: u32 = 0;
/// `emu_watch_add` action: record and end the run at the end of the block.
pub const EMU_WATCH_STOP: u32 = 1;
/// `emu_watch_add_ex` action: stores only; the store is refused and the run ends with an error (the reservation guard).
pub const EMU_WATCH_DENY: u32 = 2;
/// `EmuWatchHit.flags` bit: this hit ended the run.
pub const EMU_HIT_STOPPED: u8 = 1;
/// `EmuWatchHit.flags` bit: `value` is valid (a refused load has none).
pub const EMU_HIT_VALUE: u8 = 2;
/// `EmuTraceRec.flags` bit: `value` is valid.
pub const EMU_TRACE_VALUE: u32 = 1;

/// One watch hit. 40 bytes, no padding that matters.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuWatchHit {
    /// 1-based order number.
    pub seq: u64,
    /// `icount` at the start of the block.
    pub icount: u64,
    /// pc at the start of the block.
    pub pc: u32,
    /// Byte address of the access.
    pub addr: u32,
    /// Value (valid if `EMU_HIT_VALUE`).
    pub value: u32,
    /// The watch id.
    pub id: u32,
    /// Width in bytes.
    pub size: u8,
    /// 0 load, 1 store.
    pub kind: u8,
    /// `EMU_HIT_*` bits.
    pub flags: u8,
    /// Zero.
    pub pad: u8,
    /// Zero.
    pub reserved: u32,
}

/// One register of the access log. 32 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuRegUse {
    /// Register address.
    pub address: u32,
    /// pc of the block of the first access.
    pub first_pc: u32,
    /// Loads.
    pub reads: u64,
    /// Stores.
    pub writes: u64,
    /// `icount` of the block of the first access.
    pub first_icount: u64,
}

/// One bus trace record. 32 bytes.
#[repr(C)]
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct EmuTraceRec {
    /// 1-based order number.
    pub seq: u64,
    /// `icount` at the start of the block.
    pub icount: u64,
    /// Byte address.
    pub address: u32,
    /// Value (valid if `EMU_TRACE_VALUE`).
    pub value: u32,
    /// Width in bytes.
    pub size: u8,
    /// 0 load, 1 store.
    pub kind: u8,
    /// Boot phase: 0 stage 1, 1 stage 2, 2 prefix, 3 application.
    pub phase: u8,
    /// 0 none, 1 `BadAccess`, 2 `Misaligned`, 3 `UnknownRegister`, 4 `UnknownInstruction`, 5 `Stuck`, 6 `CrcLoop`, 7 `BusHang`, 8 other.
    pub error: u8,
    /// `EMU_TRACE_*` bits.
    pub flags: u32,
}

const _: () = assert!(size_of::<EmuWatchHit>() == 40 && size_of::<EmuRegUse>() == 32 && size_of::<EmuTraceRec>() == 32);

pub(super) fn hit(h: &WatchHit) -> EmuWatchHit {
    let flags = (u8::from(h.stop) * EMU_HIT_STOPPED) | (u8::from(h.value.is_some()) * EMU_HIT_VALUE);
    EmuWatchHit {
        seq: h.seq,
        icount: h.icount,
        pc: h.pc,
        addr: h.addr,
        value: h.value.unwrap_or(0),
        id: h.id,
        size: h.size,
        kind: u8::from(h.write),
        flags,
        ..EmuWatchHit::default()
    }
}

fn error_code(class: Option<&str>) -> u8 {
    match class {
        None => 0,
        Some("BadAccess") => 1,
        Some("Misaligned") => 2,
        Some("UnknownRegister") => 3,
        Some("UnknownInstruction") => 4,
        Some("Stuck") => 5,
        Some("CrcLoop") => 6,
        Some("BusHang") => 7,
        Some(_) => 8,
    }
}

pub(super) fn trace(t: &TraceRec) -> EmuTraceRec {
    let phase = match t.phase {
        "stage2" => 1,
        "prefix" => 2,
        "app" => 3,
        _ => 0,
    };
    EmuTraceRec {
        seq: t.seq,
        icount: t.icount,
        address: t.address,
        value: t.value.unwrap_or(0),
        size: t.size,
        kind: u8::from(t.write),
        phase,
        error: error_code(t.error),
        flags: if t.value.is_some() { EMU_TRACE_VALUE } else { 0 },
    }
}
