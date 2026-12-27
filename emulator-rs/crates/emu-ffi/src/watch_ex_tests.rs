//! The deny watch, the pc filter, the cap and the hook-scoped hit mark, on a synthetic image (no firmware).
//!
//! Code at `STORE_FN`: `movhi r7,0x200; ori r7,r7,0x100; bn.sw 0(r7),r0; bt.jr r9` (a store of zero to `TARGET`).

use super::*;
use std::ffi::{CStr, c_void};

const FLASH: usize = 16 << 20;
const STORE_FN: u32 = 0x0200_0400;
const TARGET: u32 = 0x0200_0100;
const JR: u32 = STORE_FN + 11;
const CODE: [u8; 13] = [0xc0, 0xe0, 0x40, 0x01, 0xc8, 0xe7, 0x01, 0x00, 0x0c, 0x07, 0x00, 0x85, 0x29];

fn error_of(h: *const EmuHandle) -> String {
    // SAFETY: `h` is null or a handle of this thread; the string is valid until the next call.
    unsafe { CStr::from_ptr(emu_last_error(h)) }.to_string_lossy().into_owned()
}

fn loaded() -> *mut EmuHandle {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live; `image` and `CODE` are readable for their lengths.
    unsafe {
        assert_eq!(emu_load_flash(h, image.as_ptr(), image.len()), EMU_OK);
        assert_eq!(emu_write_mem(h, STORE_FN, CODE.as_ptr(), CODE.len()), EMU_OK, "{}", error_of(h));
    }
    poke(h, 0xEE);
    h
}

fn poke(h: *mut EmuHandle, byte: u8) {
    // SAFETY: `h` is live; one readable byte.
    assert_eq!(unsafe { emu_write_mem(h, TARGET, &raw const byte, 1) }, EMU_OK);
}

fn peek(h: *mut EmuHandle) -> u8 {
    let mut byte = 0u8;
    // SAFETY: `h` is live; one writable byte.
    assert_eq!(unsafe { emu_read_mem(h, TARGET, &raw mut byte, 1) }, EMU_OK);
    byte
}

fn call(h: *mut EmuHandle) -> i32 {
    let (mut ret, mut reason) = (0, 0);
    // SAFETY: `h` is live; the outputs are valid.
    unsafe { emu_call(h, STORE_FN, std::ptr::null(), 0, std::ptr::null(), 0, 1000, &raw mut ret, &raw mut reason) }
}

fn add(h: *mut EmuHandle, kinds: u32, action: u32, flags: u32, pcs: (u32, u32)) -> (i32, u32) {
    let mut id = 0;
    // SAFETY: `h` is live; `id` is writable.
    let status = unsafe { emu_watch_add_ex(h, TARGET, 4, kinds, action, flags, pcs.0, pcs.1, &raw mut id) };
    (status, id)
}

fn hits(h: *mut EmuHandle) -> Vec<EmuWatchHit> {
    let (mut n, mut total) = (0usize, 0u64);
    let mut out = vec![EmuWatchHit::default(); 8];
    // SAFETY: `h` is live; `out` holds 8 writable entries.
    assert_eq!(unsafe { emu_watch_hits(h, out.as_mut_ptr(), 8, &raw mut n, &raw mut total) }, EMU_OK);
    out.truncate(n);
    out
}

#[test]
fn a_deny_watch_refuses_the_store_before_it_happens_and_names_the_watch() {
    let h = loaded();
    assert_eq!(add(h, 3, EMU_WATCH_DENY, 0, (0, 0)).0, EMU_ERR, "a deny watch takes stores only");
    assert_eq!(add(h, 2, EMU_WATCH_DENY, 0, (9, 5)).0, EMU_ERR, "inverted pc filter");
    assert_eq!(add(h, 2, EMU_WATCH_LOG, 4, (0, 0)).0, EMU_ERR, "unknown flag");
    assert_eq!(add(h, 2, 9, 0, (0, 0)).0, EMU_ERR, "unknown action");
    let (status, id) = add(h, EMU_WATCH_WRITE, EMU_WATCH_DENY, 0, (0, 0));
    assert_eq!(status, EMU_OK);
    assert_eq!(call(h), EMU_ERR);
    assert!(error_of(h).contains(&format!("denied by watch {id}")), "{}", error_of(h));
    assert_eq!(peek(h), 0xEE, "the store did not happen");
    let (mut present, mut stop) = (0u32, EmuWatchHit::default());
    // SAFETY: `h` is live; both out-pointers are writable.
    assert_eq!(unsafe { emu_watch_stop(h, &raw mut stop, &raw mut present) }, EMU_OK);
    assert_eq!((present, stop.addr, stop.pc, stop.kind), (1, TARGET, STORE_FN, 1));
    // SAFETY: `h` is live.
    unsafe {
        assert_eq!(emu_watch_remove(h, id), EMU_OK);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn the_pc_filter_limits_a_watch_to_the_blocks_that_start_in_it() {
    let h = loaded();
    let (_, outside) = add(h, EMU_WATCH_WRITE, EMU_WATCH_DENY, 0, (STORE_FN + 0x100, STORE_FN + 0x200));
    assert_eq!(call(h), EMU_OK, "{}", error_of(h));
    assert_eq!((peek(h), hits(h).len()), (0, 0), "a block outside the filter stores freely");
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_watch_remove(h, outside) }, EMU_OK);
    poke(h, 0xEE);
    assert_eq!(add(h, EMU_WATCH_WRITE, EMU_WATCH_LOG, 0, (STORE_FN, STORE_FN + 1)).0, EMU_OK);
    assert_eq!(call(h), EMU_OK, "{}", error_of(h));
    let seen = hits(h);
    assert_eq!((seen.len(), seen[0].pc, seen[0].addr, seen[0].value), (1, STORE_FN, TARGET, 0));
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn the_cap_keeps_the_first_hits_and_counts_the_rest() {
    let h = loaded();
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_watch_cap(h, 1) }, EMU_OK);
    assert_eq!(add(h, EMU_WATCH_WRITE, EMU_WATCH_LOG, EMU_WATCH_NO_TICK, (0, 0)).0, EMU_OK);
    assert_eq!((call(h), call(h)), (EMU_OK, EMU_OK));
    let (mut n, mut total) = (0usize, 0u64);
    // SAFETY: `h` is live; a null buffer with cap 0 asks the size.
    unsafe { emu_watch_hits(h, std::ptr::null_mut(), 0, &raw mut n, &raw mut total) };
    assert_eq!((n, total), (1, 2));
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

unsafe extern "C" fn mark(ctx: *mut c_void, _regs: *mut u32, _pc: *mut u32, scope: *mut EmuHookScope) -> u32 {
    let mut seq = u64::MAX;
    // SAFETY: `scope` is the running hook's; `seq` is writable; the test passes a live `u64` as `ctx`.
    unsafe {
        assert_eq!(emu_hook_watch_seq(scope, &raw mut seq), EMU_OK);
        *ctx.cast::<u64>() = seq;
        assert_eq!(emu_hook_watch_seq(scope, std::ptr::null_mut()), EMU_ERR);
    }
    EMU_HOOK_RUN
}

#[test]
fn a_hook_reads_how_many_hits_came_before_it() {
    let h = loaded();
    let mut at_jr = u64::MAX;
    // SAFETY: `h` is live; `at_jr` outlives the handle.
    assert_eq!(unsafe { emu_add_hook_scoped(h, JR, Some(mark), (&raw mut at_jr).cast()) }, EMU_OK);
    assert_eq!(add(h, EMU_WATCH_WRITE, EMU_WATCH_LOG, 0, (0, 0)).0, EMU_OK);
    assert_eq!(call(h), EMU_OK, "{}", error_of(h));
    assert_eq!(at_jr, 1, "the store before the jump is hit 1");
    assert_eq!(call(h), EMU_OK);
    assert_eq!(at_jr, 2);
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn an_spr_outside_the_table_can_be_allowed() {
    let h = loaded();
    // SAFETY: `h` is live.
    unsafe {
        assert_eq!(emu_write_spr(h, 0x9999, 7), EMU_ERR, "outside the assumption table");
        assert_eq!(emu_spr_allow(h, 0x1_0000), EMU_ERR, "does not fit 16 bits");
        assert_eq!(emu_spr_allow(h, 0x9999), EMU_OK);
        assert_eq!(emu_write_spr(h, 0x9999, 7), EMU_OK);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}
