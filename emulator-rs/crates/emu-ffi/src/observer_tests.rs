//! ABI 4: write, set registers, call and hooks, on a synthetic image (no firmware needed).
//!
//! Code at `CODE` (DRAM, written through `emu_write_mem`): `nop` (3 bytes), `bg.movhi r11,0x54` (4), `bt.jr r9` (2).

use super::*;
use std::ffi::{CStr, c_void};

const FLASH: usize = 16 << 20;
const CODE: u32 = 0x0200_0000;
const MOVHI: u32 = CODE + 3;
const RETURN: u32 = CODE + 7;
const FUNCTION: [u8; 9] = [0, 0, 0, 0xc1, 0x60, 0x0a, 0x81, 0x85, 0x29];

fn error_of(h: *const EmuHandle) -> String {
    // SAFETY: `h` is null or a handle of this thread; the string is valid until the next call.
    unsafe { CStr::from_ptr(emu_last_error(h)) }.to_string_lossy().into_owned()
}

fn loaded() -> *mut EmuHandle {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live and `image` is FLASH readable bytes.
    assert_eq!(unsafe { emu_load_flash(h, image.as_ptr(), image.len()) }, EMU_OK);
    // SAFETY: `h` is live and FUNCTION is 9 readable bytes.
    assert_eq!(unsafe { emu_write_mem(h, CODE, FUNCTION.as_ptr(), FUNCTION.len()) }, EMU_OK, "{}", error_of(h));
    h
}

fn destroy(h: *mut EmuHandle) {
    // SAFETY: the one destroy of a live handle.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

fn call_it(h: *mut EmuHandle, args: &[u32], stops: &[u32], limit: u64) -> (i32, u32, u32) {
    let (mut ret, mut reason) = (0xDEAD_u32, 0xDEAD_u32);
    // SAFETY: `h` is live; the slices and the two outputs are valid for the call.
    let status = unsafe {
        emu_call(h, CODE, args.as_ptr(), args.len(), stops.as_ptr(), stops.len(), limit, &raw mut ret, &raw mut reason)
    };
    (status, ret, reason)
}

#[test]
fn write_then_read_and_the_refusals() {
    let h = loaded();
    let mut got = [0u8; 9];
    // SAFETY: `h` is live and `got` is 9 writable bytes.
    assert_eq!(unsafe { emu_read_mem(h, CODE, got.as_mut_ptr(), got.len()) }, EMU_OK);
    assert_eq!(got, FUNCTION);
    let byte = [1u8];
    // SAFETY (all below): `h` is live; `byte` is one readable byte; the others are refused before use.
    unsafe {
        assert_eq!(emu_write_mem(h, 0x100, byte.as_ptr(), 1), EMU_ERR, "flash is read-only");
        assert_eq!(emu_write_mem(h, 0xF000_0000, byte.as_ptr(), 1), EMU_ERR, "outside memory");
        assert_eq!(emu_write_mem(h, u32::MAX, byte.as_ptr(), 2), EMU_ERR, "wraps past 4 GiB");
        assert!(error_of(h).contains("wrap"), "{}", error_of(h));
        assert_eq!(emu_write_mem(h, CODE, std::ptr::null(), 1), EMU_ERR);
        assert_eq!(emu_write_mem(h, CODE, std::ptr::null(), 0), EMU_OK, "an empty write is a no-op");
        assert_eq!(emu_write_mem(h, CODE, byte.as_ptr(), EMU_MAX_WRITE + 1), EMU_ERR);
        assert_eq!(emu_write_mem(std::ptr::null_mut(), CODE, byte.as_ptr(), 1), EMU_ERR);
    }
    destroy(h);
}

#[test]
fn registers_pc_and_sprs() {
    let h = loaded();
    let mut regs: Vec<u32> = (0..33).map(|n| 0x1000 + n).collect();
    let mut out = [0u32; 33];
    // SAFETY (all below): `h` is live; the buffers are as long as stated.
    unsafe {
        assert_eq!(emu_write_regs(h, regs.as_ptr(), 31), EMU_ERR);
        assert_eq!(emu_write_regs(h, regs.as_ptr(), 34), EMU_ERR);
        assert_eq!(emu_write_regs(h, std::ptr::null(), 32), EMU_ERR);
        assert_eq!(emu_write_regs(h, regs.as_ptr(), 32), EMU_OK);
        assert_eq!(emu_read_regs(h, out.as_mut_ptr(), 33), EMU_OK);
        assert_eq!((out[..32].to_vec(), out[32]), (regs[..32].to_vec(), 0x100), "32 words leave the pc alone");
        regs[32] = 0x0200_0040;
        assert_eq!(emu_write_regs(h, regs.as_ptr(), 33), EMU_OK);
        assert_eq!(emu_read_regs(h, out.as_mut_ptr(), 33), EMU_OK);
        assert_eq!(out.to_vec(), regs);
        assert_eq!(emu_set_pc(h, 0x300), EMU_OK);
        assert_eq!(emu_read_regs(h, out.as_mut_ptr(), 33), EMU_OK);
        assert_eq!(out[32], 0x300);
        assert_eq!(emu_write_spr(h, 0x5000, 0xAB), EMU_OK);
        assert_eq!(emu_write_spr(h, 0x9999, 1), EMU_ERR, "outside the assumption table");
        assert_eq!(emu_write_spr(h, 0x1_0000, 1), EMU_ERR, "does not fit 16 bits");
    }
    let mut sprs = [EmuSprEntry { number: 0, value: 0 }; 32];
    let mut count = 0usize;
    // SAFETY: `h` is live; `sprs` has 32 slots and `count` is writable.
    assert_eq!(unsafe { emu_read_sprs(h, sprs.as_mut_ptr(), sprs.len(), &raw mut count) }, EMU_OK);
    assert!(sprs[..count].iter().any(|s| (s.number, s.value) == (0x5000, 0xAB)));
    destroy(h);
}

#[test]
fn call_returns_a_value_and_every_stop_reason() {
    let h = loaded();
    let args = [1, 2, 3];
    assert_eq!(call_it(h, &args, &[], 1000), (EMU_OK, 0x54_0000, EMU_CALL_RETURNED));
    let mut regs = [0u32; 33];
    // SAFETY: `h` is live and `regs` holds 33 words.
    assert_eq!(unsafe { emu_read_regs(h, regs.as_mut_ptr(), 33) }, EMU_OK);
    assert_eq!((regs[3], regs[4], regs[5], regs[11]), (1, 2, 3, 0x54_0000));
    // A stop address is tested where a block starts (as Python `Cpu.run`), so a run-on hook at the movhi splits the block.
    let mut probe = Probe { action: EMU_HOOK_RUN, ..Probe::default() };
    assert_eq!(add(h, MOVHI, &mut probe), EMU_OK);
    assert_eq!(call_it(h, &[], &[MOVHI], 1000).2, EMU_CALL_STOP_ADDRESS, "stops at the movhi, before it");
    // SAFETY: `h` is live and `regs` holds 33 words.
    assert_eq!(unsafe { emu_read_regs(h, regs.as_mut_ptr(), 33) }, EMU_OK);
    assert_eq!(regs[32], MOVHI);
    assert!(probe.seen.is_empty(), "the stop comes before the hook");
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_remove_hook(h, MOVHI) }, EMU_OK);
    // Too many arguments, and a bad pointer, are errors that leave the outputs alone.
    assert_eq!(call_it(h, &[0; 7], &[], 1000), (EMU_ERR, 0xDEAD, 0xDEAD));
    assert!(error_of(h).contains("at most 6"), "{}", error_of(h));
    // SAFETY: `h` is live; the null outputs are refused first.
    let status = unsafe {
        emu_call(h, CODE, std::ptr::null(), 0, std::ptr::null(), 0, 10, std::ptr::null_mut(), std::ptr::null_mut())
    };
    assert_eq!(status, EMU_ERR);
    // A sled of no-ops never returns: the limit is a reason, not an error.
    let sled = [0u8; 0x400];
    // SAFETY: `h` is live and `sled` is 0x400 readable bytes.
    assert_eq!(unsafe { emu_write_mem(h, CODE, sled.as_ptr(), sled.len()) }, EMU_OK);
    let (status, _, reason) = call_it(h, &[], &[], 5);
    assert_eq!((status, reason), (EMU_OK, EMU_CALL_LIMIT));
    // A fault is an error: a jump to unmapped memory.
    // SAFETY: `h` is live; the stop list is empty.
    let status = unsafe {
        emu_call(h, 0xF000_0000, std::ptr::null(), 0, std::ptr::null(), 0, 10, &raw mut regs[0], &raw mut regs[1])
    };
    assert_eq!(status, EMU_ERR);
    destroy(h);
}

#[derive(Default)]
struct Probe {
    seen: Vec<(u32, u32)>,
    handle: usize,
    refused: Vec<i32>,
    action: u32,
}

unsafe extern "C" fn hook(ctx: *mut c_void, regs: *mut u32, pc: *mut u32) -> u32 {
    // SAFETY: the tests pass a live `Probe` as `ctx`; `regs` is 32 words and `pc` one, both live for the call.
    let (probe, regs, pc) = unsafe { (&mut *ctx.cast::<Probe>(), std::slice::from_raw_parts_mut(regs, 32), &mut *pc) };
    probe.seen.push((*pc, regs[3]));
    if probe.handle != 0 {
        let h = probe.handle as *mut EmuHandle;
        let b = [0u8];
        // SAFETY: `h` is a live handle of this thread; each call is refused before it is dereferenced.
        unsafe {
            probe.refused.push(emu_add_hook(h, RETURN, Some(hook), ctx));
            probe.refused.push(emu_remove_hook(h, MOVHI));
            probe.refused.push(emu_write_mem(h, CODE, b.as_ptr(), 1));
            probe.refused.push(emu_step(h, 1));
            let (mut r, mut why) = (0, 0);
            probe.refused.push(emu_call(
                h,
                CODE,
                std::ptr::null(),
                0,
                std::ptr::null(),
                0,
                5,
                &raw mut r,
                &raw mut why,
            ));
        }
    }
    if probe.action == EMU_HOOK_REDIRECT {
        regs[11] = 0x77;
        *pc = RETURN;
    }
    probe.action
}

fn add(h: *mut EmuHandle, addr: u32, probe: &mut Probe) -> i32 {
    // SAFETY: `h` is live; `probe` outlives the handle in every test.
    unsafe { emu_add_hook(h, addr, Some(hook), std::ptr::from_mut(probe).cast()) }
}

#[test]
fn hook_runs_on_redirects_stops_and_refuses_reentry() {
    let h = loaded();
    let mut probe = Probe { action: EMU_HOOK_RUN, handle: h as usize, ..Probe::default() };
    assert_eq!(add(h, MOVHI, &mut probe), EMU_OK, "{}", error_of(h));
    assert_eq!(call_it(h, &[9], &[], 1000), (EMU_OK, 0x54_0000, EMU_CALL_RETURNED));
    assert_eq!(probe.seen, vec![(MOVHI, 9)], "the hook saw the pc and the argument register");
    assert_eq!(probe.refused, vec![EMU_ERR; 5], "no library call from a hook, own hook and emu_call included");
    probe.handle = 0;
    probe.action = EMU_HOOK_REDIRECT;
    assert_eq!(call_it(h, &[], &[], 1000), (EMU_OK, 0x77, EMU_CALL_RETURNED), "movhi skipped, r11 from the hook");
    probe.action = EMU_HOOK_STOP;
    assert_eq!(call_it(h, &[], &[], 1000), (EMU_OK, 0x77, EMU_CALL_HOOK_STOP));
    probe.action = 9;
    assert_eq!(call_it(h, &[], &[], 1000).0, EMU_ERR);
    assert!(error_of(h).contains("action 9"), "{}", error_of(h));
    // Replacing our own hook is allowed; removing it restores the plain function.
    probe.action = EMU_HOOK_STOP;
    assert_eq!(add(h, MOVHI, &mut probe), EMU_OK);
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_remove_hook(h, MOVHI) }, EMU_OK);
    assert_eq!(call_it(h, &[], &[], 1000), (EMU_OK, 0x54_0000, EMU_CALL_RETURNED));
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_remove_hook(h, MOVHI) }, EMU_ERR, "already removed");
    destroy(h);
}

#[test]
fn machine_hooks_are_protected_and_reload_drops_the_callers() {
    let h = loaded();
    let mut probe = Probe::default();
    // 0x2B03A3 is the stock busy-delay hook of the machine.
    assert_eq!(add(h, 0x2B_03A3, &mut probe), EMU_ERR);
    assert!(error_of(h).contains("machine hook"), "{}", error_of(h));
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_remove_hook(h, 0x2B_03A3) }, EMU_ERR, "not the caller's");
    // SAFETY: `h` is live; a null function is refused.
    assert_eq!(unsafe { emu_add_hook(h, MOVHI, None, std::ptr::null_mut()) }, EMU_ERR);
    assert_eq!(add(h, MOVHI, &mut probe), EMU_OK);
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live and `image` is FLASH readable bytes.
    assert_eq!(unsafe { emu_load_flash(h, image.as_ptr(), image.len()) }, EMU_OK);
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_remove_hook(h, MOVHI) }, EMU_ERR, "the reload dropped it");
    destroy(h);
}
