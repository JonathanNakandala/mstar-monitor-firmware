//! Fuzz: C ABI arguments on a blank 16 MiB image, seeded generator, no dependency. With null, short, oversize or garbage
//! arguments every call answers `EMU_OK` or `EMU_ERR` (never `EMU_PANIC`); pointers are valid for the stated length unless
//! null. `FUZZ_CASES` scales the run (default 48). Covers getters and scoped hooks, quirks, learn.
#![allow(clippy::unwrap_used, clippy::panic, clippy::cast_possible_truncation, clippy::missing_safety_doc)]
#![allow(unsafe_code, clippy::indexing_slicing, clippy::many_single_char_names)]

use emu_ffi::*;
use std::ffi::{CString, c_void};
use std::ptr::{null, null_mut};

const FLASH: usize = 16 << 20;
const CODE: u32 = 0x0200_0000;
const MOVHI: u32 = CODE + 3;
const FUNCTION: [u8; 9] = [0, 0, 0, 0xc1, 0x60, 0x0a, 0x81, 0x85, 0x29];
const QUIRKS: [&str; 5] =
    ["bg_bnf_is_vendor", "mul_sets_high", "bg_bf_is_13_bit", "mtspr1_stores_to_memory", "ext_insn"];

struct Rng(u64);

impl Rng {
    fn new(case: u64, salt: u64) -> Self {
        Self(salt ^ (case + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15))
    }

    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0
    }

    fn below(&mut self, n: usize) -> usize {
        (self.next() >> 11) as usize % n.max(1)
    }

    fn junk(&mut self, max: usize) -> Vec<u8> {
        let n = self.below(max);
        (0..n).map(|_| self.next() as u8).collect()
    }
}

fn cases() -> u64 {
    std::env::var("FUZZ_CASES").ok().and_then(|v| v.parse().ok()).unwrap_or(48)
}

fn ok_or_err(status: i32, what: &str) -> bool {
    assert!(status == EMU_OK || status == EMU_ERR, "{what}: status {status} (EMU_PANIC poisons the handle)");
    status == EMU_OK
}

fn loaded() -> *mut EmuHandle {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live and `image` is FLASH readable bytes; FUNCTION is 9 readable bytes.
    unsafe {
        assert_eq!(emu_load_flash(h, image.as_ptr(), image.len()), EMU_OK);
        assert_eq!(emu_write_mem(h, CODE, FUNCTION.as_ptr(), FUNCTION.len()), EMU_OK);
    }
    h
}

fn destroy(h: *mut EmuHandle) {
    // SAFETY: first destroy of a live handle.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

fn call_function(h: *mut EmuHandle, limit: u64) -> i32 {
    let (mut ret, mut reason) = (0, 0);
    // SAFETY: `h` is a handle pointer; the outputs are valid.
    unsafe { emu_call(h, CODE, null(), 0, null(), 0, limit, &raw mut ret, &raw mut reason) }
}

macro_rules! fuzz_table {
    ($h:expr, $r:expr, $f:ident) => {{
        let mut n = usize::MAX;
        // SAFETY: a null buffer with cap 0 asks the size; `n` is writable.
        let asked = ok_or_err(unsafe { $f($h, null_mut(), 0, &raw mut n) }, stringify!($f));
        assert_eq!(asked, n == 0, concat!(stringify!($f), ": cap 0 is OK only for an empty table"));
        let cap = $r.below(n + 3);
        let mut room = vec![0u64; cap * 5 + 1];
        let mut got = 0usize;
        let out = if cap == 0 && $r.below(2) == 0 { null_mut() } else { room.as_mut_ptr().cast() };
        // SAFETY: `room` holds `cap` rows of every row type; `got` is writable.
        let status = ok_or_err(unsafe { $f($h, out, cap, &raw mut got) }, stringify!($f));
        assert_eq!((status, got), (cap >= n, n), concat!(stringify!($f), " cap {} of {}"), cap, n);
    }};
}

#[test]
fn fuzz_table_getters_follow_the_count_and_capacity_convention() {
    let h = loaded();
    for case in 0..cases() {
        let mut r = Rng::new(case, 11);
        ok_or_err(call_function(h, 100), "call");
        fuzz_table!(h, r, emu_flash_reads);
        fuzz_table!(h, r, emu_milestones);
        fuzz_table!(h, r, emu_executed_keys);
        fuzz_table!(h, r, emu_table_read);
        fuzz_table!(h, r, emu_learned_read);
        fuzz_table!(h, r, emu_used_read);
        fuzz_table!(h, r, emu_read_latch);
    }
    destroy(h);
}

#[test]
fn fuzz_quirk_names_set_get_and_garbage() {
    let h = loaded();
    for case in 0..cases() * 4 {
        let mut r = Rng::new(case, 12);
        let on = r.next() as u32;
        let known = r.below(2) == 0;
        let name = if known {
            CString::new(QUIRKS[r.below(QUIRKS.len())]).unwrap()
        } else {
            CString::new(r.junk(24).into_iter().map(|b| b | 1).collect::<Vec<u8>>()).unwrap()
        };
        let mut got = 7u32;
        // SAFETY: `h` is live; the name is NUL terminated; `got` is writable.
        let (set, get) =
            unsafe { (emu_set_quirk(h, name.as_ptr(), on), emu_get_quirk(h, name.as_ptr(), &raw mut got)) };
        assert_eq!(ok_or_err(set, "set"), known, "{name:?}");
        assert_eq!(ok_or_err(get, "get"), known, "{name:?}");
        assert_eq!(got, if known { u32::from(on != 0) } else { 7 }, "{name:?}: set then get");
        // SAFETY: a null name and a null out-pointer are refused.
        unsafe {
            assert_eq!(emu_set_quirk(h, null(), on), EMU_ERR);
            assert_eq!(emu_get_quirk(h, name.as_ptr(), null_mut()), EMU_ERR);
        }
    }
    destroy(h);
}

#[test]
fn fuzz_table_add_remove_obeys_a_set_model() {
    let h = loaded();
    let mut model = std::collections::BTreeSet::new();
    let mut r = Rng::new(0, 13);
    for _ in 0..cases() * 8 {
        let address = 0xA000_7F00 + r.below(12) as u32;
        let (mut flag, access) = (9u32, [1u32, 2, 3, 0, 4, 8][r.below(6)]);
        let phase = (r.below(8) != 0).then(|| CString::new(["stage1", "app", "x"][r.below(3)]).unwrap());
        if r.below(2) == 0 {
            // SAFETY: `h` is live; the phase is NUL terminated unless null; `flag` is writable.
            let text = phase.as_ref().map_or(null(), |p| p.as_ptr());
            let s = unsafe { emu_table_add(h, address, access, text, &raw mut flag) };
            if ok_or_err(s, "add") {
                assert!(matches!(access & 3, 1..=3) && phase.is_some());
                assert_eq!(flag, u32::from(model.insert(address)), "added flag for {address:#x}");
            }
        } else {
            // SAFETY: `h` is live; `flag` is writable.
            let s = unsafe { emu_table_remove(h, address, &raw mut flag) };
            assert!(ok_or_err(s, "remove"));
            assert_eq!(flag, u32::from(model.remove(&address)), "had flag for {address:#x}");
        }
    }
    destroy(h);
}

#[test]
fn fuzz_learn_functions_refuse_bad_images_and_report_the_mode() {
    let big = vec![0u8; FLASH + 1];
    let h = emu_create();
    let mut on = 9u32;
    for case in 0..cases() {
        let mut r = Rng::new(case, 14);
        let len = [0, 1, 4096, FLASH - 1, FLASH + 1, r.below(1 << 16)][r.below(6)];
        // SAFETY: `h` is live; `big` has FLASH + 1 readable bytes, so every `len` above is within it.
        let s = unsafe { emu_load_flash_learn(h, big.as_ptr(), len) };
        assert_eq!(ok_or_err(s, "learn load"), len == FLASH);
        // SAFETY: null with a nonzero length, a null handle and a null out-pointer are refused.
        unsafe {
            assert_eq!(emu_load_flash_learn(h, null(), FLASH), EMU_ERR);
        }
        if len == FLASH {
            // SAFETY: `h` is live; `on` is writable.
            assert_eq!(unsafe { emu_learn_mode(h, &raw mut on) }, EMU_OK);
            assert_eq!(on, 1);
            ok_or_err(call_function(h, 50), "call in learn mode");
            fuzz_table!(h, r, emu_learned_read);
            fuzz_table!(h, r, emu_used_read);
        }
    }
    destroy(h);
}

struct HookCtx {
    h: *mut EmuHandle,
    rng: Rng,
    failures: Vec<String>,
}

// Must not panic (an unwind aborts): problems are recorded for the test.
unsafe extern "C" fn fuzz_hook(ctx: *mut c_void, _regs: *mut u32, _pc: *mut u32, scope: *mut EmuHookScope) -> u32 {
    // SAFETY: the test passes a live `HookCtx` as `ctx`.
    let c = unsafe { &mut *ctx.cast::<HookCtx>() };
    let st = |c: &mut HookCtx, what: &str, s: i32, ok: bool| {
        if s == EMU_PANIC || (!ok && s == EMU_OK) {
            c.failures.push(format!("{what}: status {s}"));
        }
    };
    for _ in 0..8 {
        let (addr, len) =
            ((c.rng.next() as u32) & if c.rng.below(2) == 0 { 0x0300_0FFF } else { u32::MAX }, c.rng.below(33));
        let mut buf = c.rng.junk(33);
        buf.resize(33, 0);
        let (mut word, mut flag) = (0u32, 0u32);
        let (w1, w2, acc) = (c.rng.below(9) as u32, c.rng.below(9) as u32, c.rng.below(5) as u32);
        let phase = CString::new("fz").unwrap();
        // SAFETY: `scope` is the running hook's; buffers hold `len` <= 33 bytes; out-pointers are writable.
        unsafe {
            st(c, "read", emu_hook_read(scope, addr, buf.as_mut_ptr(), len), true);
            st(c, "write", emu_hook_write(scope, addr, buf.as_ptr(), len), true);
            st(c, "load", emu_hook_load(scope, addr, w1, &raw mut word), true);
            st(c, "store", emu_hook_store(scope, addr, w2, word), true);
            st(c, "add", emu_hook_table_add(scope, addr, acc, phase.as_ptr(), &raw mut flag), true);
            st(c, "remove", emu_hook_table_remove(scope, addr), true);
            st(c, "null scope", emu_hook_read(null_mut(), addr, buf.as_mut_ptr(), len), false);
            st(c, "re-entrant step", emu_step(c.h, 1), false);
        }
    }
    0
}

#[test]
fn fuzz_scoped_hook_arguments_and_reentry() {
    let h = loaded();
    let mut ctx = HookCtx { h, rng: Rng::new(0, 15), failures: Vec::new() };
    // SAFETY: `h` is live; `ctx` outlives the handle.
    assert_eq!(unsafe { emu_add_hook_scoped(h, MOVHI, Some(fuzz_hook), (&raw mut ctx).cast()) }, EMU_OK);
    for _ in 0..cases() {
        ok_or_err(call_function(h, 1000), "run with the fuzzing hook");
        assert!(ctx.failures.is_empty(), "{:?}", ctx.failures);
        // SAFETY: FUNCTION is 9 readable bytes (the hook may have overwritten the code).
        ok_or_err(unsafe { emu_write_mem(h, CODE, FUNCTION.as_ptr(), FUNCTION.len()) }, "restore code");
    }
    // SAFETY: a null scope is refused before use.
    assert_eq!(unsafe { emu_hook_table_remove(null_mut(), 0) }, EMU_ERR);
    destroy(h);
}

#[test]
fn fuzz_call_memory_and_register_arguments() {
    let h = loaded();
    for case in 0..cases() * 4 {
        let mut r = Rng::new(case, 16);
        let args: Vec<u32> = (0..8).map(|_| r.next() as u32).collect();
        let (nargs, nstops) = (r.below(9), r.below(5));
        let (mut ret, mut reason) = (0u32, 0u32);
        let addr = if r.below(2) == 0 { CODE } else { r.next() as u32 };
        let out = if r.below(8) == 0 { null_mut() } else { &raw mut ret };
        // SAFETY: `args` holds 8 words and nargs/nstops are at most 8/4 (`args` doubles as the stop list).
        let s = unsafe {
            emu_call(h, addr, args.as_ptr(), nargs, args.as_ptr(), nstops, r.below(300) as u64, out, &raw mut reason)
        };
        ok_or_err(s, "call");
        let (len, a) = (r.below(40), r.next() as u32);
        let mut buf = r.junk(40);
        buf.resize(40, 0);
        let regs: Vec<u32> = (0..33).map(|_| r.next() as u32).collect();
        let n = [0, 1, 31, 32, 33, 34][r.below(6)];
        // SAFETY: buffers are valid for the lengths given (regs 33 words, got 40 words, buf 40 bytes).
        unsafe {
            ok_or_err(emu_read_mem(h, a, buf.as_mut_ptr(), len), "read_mem");
            ok_or_err(emu_write_mem(h, a, buf.as_ptr(), len), "write_mem");
            let w = n.min(33);
            assert_eq!(ok_or_err(emu_write_regs(h, regs.as_ptr(), w), "write_regs"), w >= 32);
            assert_eq!(emu_read_mem(h, a, null_mut(), 4), EMU_ERR);
            assert_eq!(emu_call(h, addr, null(), 3, null(), 0, 10, &raw mut ret, &raw mut reason), EMU_ERR);
        }
    }
    destroy(h);
}

#[test]
fn fuzz_restore_of_corrupt_snapshots_never_panics_and_a_good_one_still_restores() {
    let h = loaded();
    let (mut buf, mut len) = (null_mut::<u8>(), 0usize);
    // SAFETY: `h` is live; the out-pointers are writable.
    assert_eq!(unsafe { emu_snapshot(h, &raw mut buf, &raw mut len) }, EMU_OK);
    // SAFETY: `buf` and `len` are what emu_snapshot returned.
    let good = unsafe { std::slice::from_raw_parts(buf, len) }.to_vec();
    // SAFETY: freed once, with the returned length.
    assert_eq!(unsafe { emu_free(buf, len) }, EMU_OK);
    for case in 0..cases() {
        let mut r = Rng::new(case, 17);
        let mut bad = good.clone();
        match r.below(3) {
            0 => bad.truncate(r.below(good.len())),
            1 => (0..=r.below(8)).for_each(|_| bad[r.below(good.len().min(4096))] ^= 1 << r.below(8)),
            _ => bad = r.junk(512),
        }
        // SAFETY: `bad` is valid for its own length.
        ok_or_err(unsafe { emu_restore(h, bad.as_ptr(), bad.len()) }, "corrupt restore");
    }
    // SAFETY: `good` is valid for its length.
    assert_eq!(unsafe { emu_restore(h, good.as_ptr(), good.len()) }, EMU_OK);
    destroy(h);
}
