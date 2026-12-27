//! `emu_step_insn` and `emu_watch_exact` on the synthetic module of `watch_ex_tests` (no firmware).
//!
//! Code at `STORE_FN`: `movhi r7,0x200; ori r7,r7,0x100; bn.sw 0(r7),r0; bt.jr r9`.

use super::*;

const FLASH: usize = 16 << 20;
const STORE_FN: u32 = 0x0200_0400;
const TARGET: u32 = 0x0200_0100;
const CODE: [u8; 13] = [0xc0, 0xe0, 0x40, 0x01, 0xc8, 0xe7, 0x01, 0x00, 0x0c, 0x07, 0x00, 0x85, 0x29];

fn loaded() -> *mut EmuHandle {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live; `image` and `CODE` are readable for their lengths.
    unsafe {
        assert_eq!(emu_load_flash(h, image.as_ptr(), image.len()), EMU_OK);
        assert_eq!(emu_write_mem(h, STORE_FN, CODE.as_ptr(), CODE.len()), EMU_OK);
        assert_eq!(emu_set_pc(h, STORE_FN), EMU_OK);
    }
    h
}

fn stop_of(h: *mut EmuHandle) -> Option<EmuWatchHit> {
    let (mut present, mut hit) = (0u32, EmuWatchHit::default());
    // SAFETY: `h` is live; both out-pointers are writable.
    assert_eq!(unsafe { emu_watch_stop(h, &raw mut hit, &raw mut present) }, EMU_OK);
    (present == 1).then_some(hit)
}

#[test]
fn a_step_is_one_instruction_and_a_watch_hit_is_read_as_after_any_run() {
    let h = loaded();
    let mut id = 0;
    // SAFETY: `h` is live; `id` is writable.
    unsafe { assert_eq!(emu_watch_add(h, TARGET, 4, EMU_WATCH_WRITE, EMU_WATCH_STOP, &raw mut id), EMU_OK) };
    let mut ran = 9;
    for _ in 0..2 {
        // SAFETY: `h` is live; `ran` is writable.
        assert_eq!(unsafe { emu_step_insn(h, &raw mut ran) }, EMU_OK);
        assert_eq!((ran, stop_of(h).is_none()), (1, true));
    }
    // SAFETY: `h` is live; `ran` is writable.
    assert_eq!(unsafe { emu_step_insn(h, &raw mut ran) }, EMU_OK);
    let hit = stop_of(h).expect("the store");
    assert_eq!((hit.pc, hit.addr), (STORE_FN + 8, TARGET));
    // SAFETY: `h` is live; a null `ran` is an error status.
    assert_eq!(unsafe { emu_step_insn(h, std::ptr::null_mut()) }, EMU_ERR);
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn exact_mode_stops_after_the_accessing_instruction() {
    for (exact, want) in [(0, EMU_CALL_RETURNED), (1, EMU_CALL_HOOK_STOP)] {
        let h = loaded();
        let mut id = 0;
        // SAFETY: `h` is live; `id`, `ret` and `reason` are writable.
        let (mut ret, mut reason) = (0, 0);
        unsafe {
            assert_eq!(emu_watch_exact(h, exact), EMU_OK);
            assert_eq!(emu_watch_add(h, TARGET, 4, EMU_WATCH_WRITE, EMU_WATCH_STOP, &raw mut id), EMU_OK);
            let at =
                emu_call(h, STORE_FN, std::ptr::null(), 0, std::ptr::null(), 0, 1000, &raw mut ret, &raw mut reason);
            assert_eq!(at, EMU_OK);
        }
        let hit = stop_of(h).expect("the store");
        assert_eq!(hit.pc, STORE_FN, "the hit keeps the block start, exact {exact}");
        // Block mode runs on to the return; exact mode ends the run at the instruction after the store.
        assert_eq!(reason, want, "exact {exact}");
        // SAFETY: `h` is live.
        assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
    }
}
