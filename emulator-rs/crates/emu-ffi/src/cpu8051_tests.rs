//! The 8051 entry points: a small program, the XDATA model and event log, stops, the written-IRAM map and the refusals.

use crate::cpu8051_model::{EVENT_SFR, EVENT_XREAD, EVENT_XWRITE};
use crate::*;
use std::ffi::c_void;

/// MOV A,#5; MOV DPTR,#0x1234; MOVX @DPTR,A; MOVX A,@DPTR; PUSH ACC; MOV P1,#0xAA; SJMP $.
const PROGRAM: [u8; 14] = [0x74, 5, 0x90, 0x12, 0x34, 0xF0, 0xE0, 0xC0, 0xE0, 0x75, 0x90, 0xAA, 0x80, 0xFE];

fn make(code: &[u8]) -> *mut Emu8051 {
    let lens = [code.len() as u32];
    // SAFETY: one image of `lens[0]` bytes.
    let h = unsafe { emu8051_create(code.as_ptr(), lens.as_ptr(), 1) };
    assert!(!h.is_null());
    h
}

fn get(h: *mut Emu8051, field: u32) -> u64 {
    let mut v = 0;
    // SAFETY: live handle, writable out.
    assert_eq!(unsafe { emu8051_get(h, field, &raw mut v) }, 0);
    v
}

fn read(h: *mut Emu8051, space: u32, addr: u32, len: usize) -> Vec<u8> {
    let mut buf = vec![0u8; len];
    // SAFETY: live handle, `len` writable bytes.
    assert_eq!(unsafe { emu8051_read(h, space, addr, buf.as_mut_ptr(), len) }, 0);
    buf
}

fn run(h: *mut Emu8051, budget: u64, stops: &[u16], flags: u32) -> (u64, u32) {
    let (mut n, mut why) = (0, 0);
    // SAFETY: live handle, valid stops slice and out pointers.
    assert_eq!(unsafe { emu8051_run(h, budget, stops.as_ptr(), stops.len(), flags, &raw mut n, &raw mut why) }, 0);
    (n, why)
}

#[test]
fn runs_a_program_and_stops_before_the_stop_address() {
    let h = make(&PROGRAM);
    assert_eq!(run(h, 100, &[9], 0), (5, 1));
    assert_eq!(get(h, EMU8051_PC), 9);
    assert_eq!(read(h, EMU8051_SFR, 0xE0, 1), [5]);
    assert_eq!(read(h, EMU8051_XDATA, 0x1234, 1), [5]);
    // The push wrote IRAM 8 (SP 7 -> 8) and nothing was marked by the pokes below.
    assert_eq!(get(h, EMU8051_MAX_SP), 8);
    // Standing on a stop runs nothing, unless the first test is skipped.
    assert_eq!(run(h, 100, &[9], 0), (0, 1));
    assert_eq!(run(h, 1, &[9], 1), (1, 0));
    assert_eq!(read(h, EMU8051_SFR, 0x90, 1), [0xAA]);
    // SAFETY: live handle.
    assert_eq!(unsafe { emu8051_destroy(h) }, 0);
    // SAFETY: a destroyed handle is detected by the registry, not dereferenced.
    assert_eq!(unsafe { emu8051_destroy(h) }, 1);
    // SAFETY: as above.
    assert_eq!(unsafe { emu8051_step(h) }, 1);
}

unsafe extern "C" fn model(ctx: *mut c_void, addr: u32, is_write: i32, value: *mut u32) -> i32 {
    // SAFETY: the test passes a live `Vec<(u32, bool)>` as `ctx` and a writable `value`.
    let (seen, value) = unsafe { (&mut *ctx.cast::<Vec<(u32, bool)>>(), &mut *value) };
    seen.push((addr, is_write != 0));
    if is_write == 0 {
        *value = 0x40 + (addr & 0xF);
    }
    // SAFETY: a call made from the model is refused before the handle is touched.
    assert_eq!(unsafe { emu8051_step(std::ptr::null_mut()) }, 1);
    0
}

#[test]
fn model_serves_xdata_and_events_are_ordered() {
    let h = make(&PROGRAM);
    let mut seen: Vec<(u32, bool)> = Vec::new();
    let mut mask = [0u8; 16];
    mask[2] = 1; // SFR 0x90
    // SAFETY: live handle; `seen` outlives the model; the mask has 16 bytes.
    unsafe {
        assert_eq!(emu8051_set_model(h, Some(model), (&raw mut seen).cast()), 0);
        assert_eq!(emu8051_log(h, 1, mask.as_ptr()), 0);
    }
    run(h, 100, &[12], 0);
    assert_eq!(seen, [(0x1234, true), (0x1234, false)]);
    // The read came from the model (0x44), not from the written 5.
    assert_eq!(read(h, EMU8051_SFR, 0xE0, 1), [0x44]);
    let mut ev = [0u32; 8];
    let mut count = 0usize;
    // SAFETY: live handle, 8 writable words.
    assert_eq!(unsafe { emu8051_events(h, ev.as_mut_ptr(), 8, &raw mut count, 1) }, 0);
    assert_eq!(count, 3);
    assert_eq!(ev[0], EVENT_XWRITE << 24 | 5 << 16 | 0x1234);
    assert_eq!(ev[1], EVENT_XREAD << 24 | 0x44 << 16 | 0x1234);
    assert_eq!(ev[2], EVENT_SFR << 24 | 0xAA << 16 | 0x90);
    assert_eq!(get(h, EMU8051_EVENTS), 0);
    let mut w = [0u8; 256];
    // SAFETY: live handle, 256 writable bytes.
    assert_eq!(unsafe { emu8051_iram_written(h, w.as_mut_ptr(), 1) }, 0);
    assert_eq!((w[8], w.iter().filter(|b| **b != 0).count()), (1, 1));
    // SAFETY: live handle.
    unsafe { emu8051_destroy(h) };
}

#[test]
fn refusals_and_banks() {
    let a = [0x74, 1, 0x80, 0xFE];
    let b = [0x74, 2, 0x80, 0xFE];
    let both: Vec<u8> = a.iter().chain(b.iter()).copied().collect();
    let lens = [4u32, 4];
    // SAFETY: two images of 4 bytes.
    let h = unsafe { emu8051_create(both.as_ptr(), lens.as_ptr(), 2) };
    assert_eq!(get(h, EMU8051_BANKS), 2);
    // SAFETY: live handle.
    unsafe {
        assert_eq!(emu8051_set(h, EMU8051_BANK, 1), 0);
        assert_eq!(emu8051_set(h, EMU8051_BANK, 2), 1);
        assert_eq!(emu8051_set(h, 99, 0), 1);
        assert_eq!(emu8051_get(h, 99, &mut 0), 1);
        assert_eq!(emu8051_read(h, EMU8051_SFR, 0x7F, [0u8; 1].as_mut_ptr(), 1), 1);
        assert_eq!(emu8051_write(h, EMU8051_CODE, 0, [0u8; 1].as_ptr(), 1), 1);
        assert_eq!(emu8051_write(h, EMU8051_XDATA, 0xFFFF, [0u8; 2].as_ptr(), 2), 1);
    }
    assert_eq!(read(h, EMU8051_CODE, 0, 2), [0x74, 2]);
    // An unknown opcode (0xA5) is an error, with the instruction counted.
    let h2 = make(&[0xA5]);
    // SAFETY: live handle.
    assert_eq!(unsafe { emu8051_step(h2) }, 1);
    assert_eq!(get(h2, EMU8051_ICOUNT), 1);
    // SAFETY: live handles.
    unsafe {
        emu8051_destroy(h);
        emu8051_destroy(h2);
    }
}
