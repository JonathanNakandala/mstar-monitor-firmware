//! Board profiles over the C ABI: detection, loading by name, padding, refusals; never `EMU_PANIC`.
#![allow(clippy::unwrap_used, clippy::panic, clippy::missing_safety_doc, unsafe_code, clippy::indexing_slicing)]

use emu_ffi::*;
use std::ffi::{CStr, CString, c_char};
use std::ptr::{null, null_mut};

/// An image carrying the identity bytes of a profile (`dell`: 16 MiB, else the 2 MiB 27GL850 layout).
fn image(dell: bool) -> Vec<u8> {
    let mut v = vec![0u8; if dell { 16 << 20 } else { 2 << 20 }];
    let (desc, table, string) = if dell { (0x10000, 0x32080, b"MST9U4 ") } else { (0x11000, 0x33080, b"MST9U5 ") };
    v[desc..desc + 4].copy_from_slice(if dell { &[0x80, 0, 3, 0] } else { &[0x80, 0x10, 3, 0] });
    v[table..table + 8].copy_from_slice(&[0x54, 0x45, 0x4c, 9, 0x58, 0x33, 0x69, 0]);
    v[0xff00..0xff07].copy_from_slice(string);
    if dell {
        // The Dell profile also checks the stage-1 build date, which tells it from the KTC and Dough builds.
        v[0xffc0..0xffcb].copy_from_slice(b"Apr 14 2017");
    }
    v
}

fn detect(data: &[u8]) -> Result<String, i32> {
    let mut buf = [0 as c_char; 64];
    let mut needed = 0usize;
    // SAFETY: valid slices and out pointers for the stated lengths.
    let s = unsafe { emu_detect_board(data.as_ptr(), data.len(), buf.as_mut_ptr(), buf.len(), &raw mut needed) };
    if s != EMU_OK {
        return Err(s);
    }
    // SAFETY: the library wrote a NUL-terminated string into `buf`.
    Ok(unsafe { CStr::from_ptr(buf.as_ptr()) }.to_str().unwrap().to_owned())
}

#[test]
fn detection_names_the_profile_or_refuses() {
    assert_eq!(detect(&image(true)).unwrap(), "dell-up2718q");
    assert_eq!(detect(&image(false)).unwrap(), "lg-27gl850");
    assert_eq!(detect(&vec![0u8; 16 << 20]), Err(EMU_ERR));
    assert_eq!(detect(&[]), Err(EMU_ERR));
    // SAFETY: null with length 0 is the documented empty buffer; the length pointer is null on purpose (an error).
    assert_eq!(unsafe { emu_detect_board(null(), 0, null_mut(), 0, null_mut()) }, EMU_ERR);
    // The size question: cap 0 and a null buffer set only `needed`.
    let data = image(true);
    let mut needed = 0usize;
    // SAFETY: valid data; null buffer with cap 0.
    assert_eq!(unsafe { emu_detect_board(data.as_ptr(), data.len(), null_mut(), 0, &raw mut needed) }, EMU_OK);
    assert_eq!(needed, "dell-up2718q".len() + 1);
    let mut small = [0 as c_char; 4];
    // SAFETY: valid data and buffer.
    assert_eq!(unsafe { emu_detect_board(data.as_ptr(), data.len(), small.as_mut_ptr(), 4, &raw mut needed) }, EMU_ERR);
}

#[test]
fn a_profile_file_is_a_board_name() {
    // `board` may be the path of an `emu.board/1` file (a variant of an embedded profile); a missing file is an error.
    let h = emu_create();
    let data = image(false);
    let file = std::env::temp_dir().join(format!("o11y_board_{}.json", std::process::id()));
    let embedded_text = include_str!("../../../data/boards/lg-27gl850.json");
    std::fs::write(&file, embedded_text).unwrap();
    let name = CString::new(file.to_str().unwrap()).unwrap();
    let missing = CString::new("/nonexistent/o11y_board.json").unwrap();
    // SAFETY: live handle, valid data and names.
    unsafe {
        assert_eq!(emu_load_flash_board(h, data.as_ptr(), data.len(), name.as_ptr(), 0), EMU_OK);
        let mut buf = [0 as c_char; 32];
        let mut needed = 0usize;
        assert_eq!(emu_board_id(h, buf.as_mut_ptr(), 32, &raw mut needed), EMU_OK);
        assert_eq!(CStr::from_ptr(buf.as_ptr()).to_str().unwrap(), "lg-27gl850");
        assert_eq!(emu_load_flash_board(h, data.as_ptr(), data.len(), missing.as_ptr(), 0), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
    let _ = std::fs::remove_file(&file);
}

#[test]
fn loading_by_name_pads_the_short_dump_and_reports_the_board() {
    let h = emu_create();
    let data = image(false);
    let name = CString::new("lg-27gl850").unwrap();
    // SAFETY: live handle, valid data and name.
    unsafe {
        assert_eq!(emu_load_flash_board(h, data.as_ptr(), data.len(), name.as_ptr(), 0), EMU_OK);
        let mut buf = [0 as c_char; 32];
        let mut needed = 0usize;
        assert_eq!(emu_board_id(h, buf.as_mut_ptr(), 32, &raw mut needed), EMU_OK);
        assert_eq!(CStr::from_ptr(buf.as_ptr()).to_str().unwrap(), "lg-27gl850");
        let mut byte = [0u8; 1];
        assert_eq!(emu_read_mem(h, 0x20_0000, byte.as_mut_ptr(), 1), EMU_OK);
        assert_eq!(
            emu_load_flash_board(h, data.as_ptr(), data.len(), null(), 1),
            EMU_OK,
            "null name: auto, learn mode"
        );
        let dell = CString::new("dell-up2718q").unwrap();
        assert_eq!(
            emu_load_flash_board(h, data.as_ptr(), data.len(), dell.as_ptr(), 0),
            EMU_ERR,
            "2 MiB is not a Dell dump"
        );
        let bogus = CString::new("nope").unwrap();
        assert_eq!(emu_load_flash_board(h, data.as_ptr(), data.len(), bogus.as_ptr(), 0), EMU_ERR);
        assert_eq!(emu_load_flash_board(h, null(), 5, name.as_ptr(), 0), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn the_plain_loader_still_demands_16_mib() {
    let h = emu_create();
    let data = image(false);
    // SAFETY: live handle, valid data.
    unsafe {
        assert_eq!(emu_load_flash(h, data.as_ptr(), data.len()), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}
