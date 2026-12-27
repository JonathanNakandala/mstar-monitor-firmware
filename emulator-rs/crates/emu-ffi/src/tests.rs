//! Boundary tests: null, short, oversize, double free, stale handles, layout sizes. They run on a blank 16 MiB image (the
//! machine is built, never stepped past reset), so they need no firmware.

use super::*;
use std::ffi::CStr;

const FLASH: usize = 16 << 20;

fn error_of(h: *const EmuHandle) -> String {
    // SAFETY: `h` is null or a handle of this thread; the string is valid until the next call.
    unsafe { CStr::from_ptr(emu_last_error(h)) }.to_string_lossy().into_owned()
}

fn loaded() -> *mut EmuHandle {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live and `image` is FLASH readable bytes.
    assert_eq!(unsafe { emu_load_flash(h, image.as_ptr(), image.len()) }, EMU_OK, "{}", error_of(h));
    h
}

#[test]
fn layout_sizes_are_fixed() {
    assert_eq!(size_of::<EmuStateFields>(), 264);
    assert_eq!(size_of::<EmuSprEntry>(), 8);
    assert_eq!(size_of::<EmuLatchEntry>(), 16);
    assert_eq!(emu_abi_version(), emu_core::ABI_VERSION);
    assert_eq!(emu_abi_version(), 4);
}

#[test]
fn lifecycle_and_double_destroy() {
    let h = emu_create();
    assert!(!h.is_null());
    let short = [0u8; 8];
    // SAFETY: `h` is live and `short` is 8 readable bytes.
    assert_eq!(unsafe { emu_load_flash(h, short.as_ptr(), short.len()) }, EMU_ERR);
    assert!(error_of(h).contains("16 MiB"), "{}", error_of(h));
    // SAFETY: first destroy of a handle from `emu_create`.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
    // SAFETY: a second destroy is refused by the registry, not performed.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_ERR);
    // SAFETY: a stale handle is detected, not dereferenced.
    assert_eq!(unsafe { emu_step(h, 1) }, EMU_ERR);
    assert!(error_of(std::ptr::null()).contains("destroyed"));
    // SAFETY: null is explicitly refused.
    assert_eq!(unsafe { emu_destroy(std::ptr::null_mut()) }, EMU_ERR);
}

#[test]
fn null_and_missing_machine_are_errors() {
    let null = std::ptr::null_mut();
    // SAFETY: null handles are refused before any dereference.
    unsafe {
        assert_eq!(emu_load_flash(null, std::ptr::null(), 0), EMU_ERR);
        assert_eq!(emu_step(null, 1), EMU_ERR);
        assert_eq!(emu_read_mem(null, 0, std::ptr::null_mut(), 0), EMU_ERR);
    }
    let h = emu_create();
    // SAFETY: `h` is live; there is no machine, and a null image is refused.
    unsafe {
        assert_eq!(emu_step(h, 1), EMU_ERR);
        assert!(error_of(h).contains("no machine"));
        assert_eq!(emu_load_flash(h, std::ptr::null(), 16 << 20), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn memory_and_register_reads_check_their_buffers() {
    let h = loaded();
    let mut buf = [0xAAu8; 16];
    let mut regs = [0u32; 40];
    // SAFETY: `h` is live; every buffer is as long as stated.
    unsafe {
        assert_eq!(emu_read_mem(h, 0x100, buf.as_mut_ptr(), buf.len()), EMU_OK, "{}", error_of(h));
        assert_eq!(buf, [0u8; 16]);
        assert_eq!(emu_read_mem(h, 0x100, std::ptr::null_mut(), 4), EMU_ERR);
        assert_eq!(emu_read_mem(h, 0x100, buf.as_mut_ptr(), EMU_MAX_READ + 1), EMU_ERR);
        assert_eq!(emu_read_mem(h, 0xF000_0000, buf.as_mut_ptr(), 4), EMU_ERR, "outside memory");
        assert_eq!(emu_read_regs(h, regs.as_mut_ptr(), 32), EMU_ERR, "short");
        assert_eq!(emu_read_regs(h, regs.as_mut_ptr(), regs.len()), EMU_OK, "oversize is fine");
        assert_eq!(regs[32], 0x100, "pc at reset");
        assert_eq!(regs[33], 0, "extra slots untouched");
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn state_fields_refuse_a_wrong_layout_and_report_tables() {
    let h = loaded();
    // SAFETY: all-zero is a valid `EmuStateFields` (plain integers).
    let mut f: EmuStateFields = unsafe { std::mem::zeroed() };
    // SAFETY: `h` is live and `f` is a writable struct.
    unsafe {
        assert_eq!(emu_state_fields(h, &raw mut f), EMU_ERR, "size and version not set");
        assert!(error_of(h).contains("mismatch"));
        f.size = size_of::<EmuStateFields>() as u32;
        f.version = EMU_STATE_FIELDS_VERSION;
        f.flags = EMU_FIELDS_SRAM;
        assert_eq!(emu_state_fields(h, &raw mut f), EMU_OK, "{}", error_of(h));
        assert_eq!((f.pc, f.phase, f.computed), (0x100, 0, EMU_FIELDS_SRAM));
        assert_eq!(f.dram_sha256, [0; 32]);
        assert_ne!(f.sram_sha256, [0; 32]);
        assert_eq!(emu_state_fields(h, std::ptr::null_mut()), EMU_ERR);
        let mut n = 0usize;
        assert_eq!(
            emu_read_sprs(h, std::ptr::null_mut(), 0, &raw mut n),
            if f.sprs_len == 0 { EMU_OK } else { EMU_ERR }
        );
        assert_eq!(n, f.sprs_len as usize);
        let mut latch = vec![EmuLatchEntry::default(); f.latch_len as usize];
        assert_eq!(emu_read_latch(h, latch.as_mut_ptr(), latch.len(), &raw mut n), EMU_OK);
        assert_eq!(emu_read_latch(h, std::ptr::null_mut(), 0, std::ptr::null_mut()), EMU_ERR, "null count");
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn snapshot_roundtrip_double_free_and_bad_restore() {
    let h = loaded();
    let (mut buf, mut len) = (std::ptr::null_mut::<u8>(), 0usize);
    // SAFETY: `h` is live; the out-pointers are writable; the buffer is freed once with its own length.
    unsafe {
        assert_eq!(emu_snapshot(h, &raw mut buf, &raw mut len), EMU_OK, "{}", error_of(h));
        assert!(len > 0 && !buf.is_null());
        assert_eq!(emu_snapshot(h, std::ptr::null_mut(), &raw mut len), EMU_ERR);
        assert_eq!(emu_advance(h, 5), EMU_ERR, "the tick word is in read-only flash on a blank image");
        assert_eq!(emu_restore(h, buf, len), EMU_OK, "{}", error_of(h));
        assert_eq!(emu_restore(h, buf, len / 2), EMU_ERR, "truncated snapshot");
        assert_eq!(emu_restore(h, std::ptr::null(), 10), EMU_ERR);
        assert_eq!(emu_free(buf, len + 1), EMU_ERR, "wrong length");
        assert_eq!(emu_free(buf, len), EMU_OK);
        assert_eq!(emu_free(buf, len), EMU_ERR, "double free");
        assert_eq!(emu_free(std::ptr::null_mut(), 0), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn attachments_and_phase_arguments() {
    let h = loaded();
    let part = vec![0x5Au8; 0x2_0000];
    let mut back = vec![0u8; 0x2_0000];
    // SAFETY: `h` is live; buffers are as long as stated.
    unsafe {
        assert_eq!(emu_attach_signal(h, EMU_SIGNAL_DP_4K60), EMU_OK);
        assert_eq!(emu_attach_signal(h, EMU_SIGNAL_NONE), EMU_OK);
        assert_eq!(emu_attach_signal(h, 99), EMU_ERR);
        assert_eq!(emu_read_eeprom(h, back.as_mut_ptr(), back.len()), EMU_ERR, "none attached");
        assert_eq!(emu_attach_eeprom(h, part.as_ptr(), 100), EMU_ERR, "wrong size");
        assert_eq!(emu_attach_eeprom(h, std::ptr::null(), 5), EMU_ERR, "null with length");
        assert_eq!(emu_attach_eeprom(h, part.as_ptr(), part.len()), EMU_OK, "{}", error_of(h));
        assert_eq!(emu_attach_eeprom(h, part.as_ptr(), part.len()), EMU_ERR, "twice");
        assert_eq!(emu_read_eeprom(h, back.as_mut_ptr(), 10), EMU_ERR, "short");
        assert_eq!(emu_read_eeprom(h, back.as_mut_ptr(), back.len()), EMU_OK);
        assert_eq!(back, part);
        assert_eq!(emu_run_to_phase(h, 0), EMU_ERR);
        assert_eq!(emu_run_to_phase(h, 9), EMU_ERR);
        assert_eq!(emu_run_until(h, std::ptr::null(), 3, 10), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn a_panic_poisons_the_handle_not_the_process() {
    let h = emu_create();
    let status = handle::call(h, |_| -> Result<(), String> { std::panic::panic_any("boom") });
    assert_eq!(status, EMU_PANIC);
    // SAFETY: `h` is live; a poisoned handle refuses calls but can be destroyed.
    unsafe {
        assert_eq!(emu_step(h, 1), EMU_PANIC);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}
