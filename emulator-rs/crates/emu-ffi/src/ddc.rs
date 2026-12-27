//! `emu_ddc_send`: one DDC/CI message through the firmware's own main loop, on the loaded machine, with NO snapshot
//! restore between calls (the `emu ddc` command restores before every message; a caller that needs a session, such as
//! set-then-get, uses this). The machine must be at the top of the main loop for the first message.

// Every slice below is bounds-checked first (`check`, `min` with the length, fixed-size arrays), so indexing cannot fail.
#![allow(clippy::indexing_slicing)]

use crate::handle::{EmuHandle, call, in_slice, out_slice};
use emu_machine::DdcHost;

/// Longest reply the record holds (a DDC/CI reply is at most 0x7F + 2 bytes).
pub const EMU_DDC_REPLY_MAX: usize = 136;
/// Longest `ended` text kept (cut, NUL terminated).
pub const EMU_DDC_ENDED_MAX: usize = 256;

/// What a message got back. 408 bytes, no padding.
#[repr(C)]
pub struct EmuDdcReply {
    /// For a hang: the register address a load never completed at (valid if `has_hung`).
    pub hung_at: u32,
    /// 1 if `hung_at` is valid.
    pub has_hung: u32,
    /// Bytes of `reply` in use (length byte, data and checksum).
    pub reply_len: u32,
    /// Bytes of `ended` in use, without the NUL.
    pub ended_len: u32,
    /// The reply bytes.
    pub reply: [u8; EMU_DDC_REPLY_MAX],
    /// `replied`, `no reply`, `hang`, ... or the emulator's error text, NUL terminated.
    pub ended: [u8; EMU_DDC_ENDED_MAX],
}

/// `kind` for [`emu_ddc_send`]: `payload` is the raw message.
pub const EMU_DDC_RAW: u32 = 0;
/// Get VCP: `arg` is the code.
pub const EMU_DDC_GET_VCP: u32 = 1;
/// Set VCP: `arg` is `code << 16 | value`.
pub const EMU_DDC_SET_VCP: u32 = 2;
/// Vendor register read: `arg` is the handle.
pub const EMU_DDC_READ_REGISTER: u32 = 3;

/// Sends one message and fills `out`. `absent` lists register banks taken as not clocked. `passes` is how many times the
/// main loop runs (2 in the Python default).
///
/// # Safety
/// `h` must be a handle pointer; `payload` must have `len` readable bytes, `absent` `nabsent` readable u32, `out` be writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_ddc_send(
    h: *mut EmuHandle,
    kind: u32,
    payload: *const u8,
    len: usize,
    arg: u32,
    port: u32,
    passes: u32,
    absent: *const u32,
    nabsent: usize,
    out: *mut EmuDdcReply,
) -> i32 {
    call(h, |handle| {
        // SAFETY: per the contract; null is rejected inside.
        let (payload, absent) = unsafe { (in_slice(payload, len)?, in_slice(absent, nabsent)?) };
        // SAFETY: per the contract.
        let out = unsafe { out_slice(out, 1) }?.first_mut().ok_or("null out")?;
        let mut host = DdcHost::new(handle.machine()?, absent);
        let reply = match kind {
            EMU_DDC_RAW => host.send(payload, port, passes),
            EMU_DDC_GET_VCP => host.get_vcp(arg as u8, port),
            EMU_DDC_SET_VCP => host.set_vcp((arg >> 16) as u8, arg as u16, port),
            EMU_DDC_READ_REGISTER => host.read_register(arg, port),
            _ => return Err(format!("emu_ddc_send: unknown kind {kind}")),
        }
        .map_err(|e| e.to_string())?;
        out.hung_at = reply.hung_at.unwrap_or(0);
        out.has_hung = u32::from(reply.hung_at.is_some());
        let r = reply.reply.get(..EMU_DDC_REPLY_MAX).unwrap_or(&reply.reply);
        out.reply = [0; EMU_DDC_REPLY_MAX];
        out.reply[..r.len()].copy_from_slice(r);
        out.reply_len = r.len() as u32;
        let e = reply.ended.as_bytes();
        let e = e.get(..EMU_DDC_ENDED_MAX - 1).unwrap_or(e);
        out.ended = [0; EMU_DDC_ENDED_MAX];
        out.ended[..e.len()].copy_from_slice(e);
        out.ended_len = e.len() as u32;
        Ok(())
    })
}
