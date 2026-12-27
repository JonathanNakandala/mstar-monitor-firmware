//! Board profiles over the C ABI (appended to ABI 4: no version bump, Python probes with `hasattr`).
//!
//! `emu_load_flash_board` loads an image with a named profile or by auto-detection (no fallback: the library has no
//! stderr to explain one, an image no profile matches is refused with the reason as the error text);
//! `emu_board_id` names the profile of the loaded machine; `emu_detect_board` names the profile an image matches
//! without building a machine. `emu_load_flash` is unchanged and always the Dell UP2718Q model.

use crate::handle::{EmuHandle, call, fail, in_slice, with_machine};
use emu_machine::{Board, Decision, Machine, embedded};
use std::ffi::{CStr, c_char};
use std::panic::{AssertUnwindSafe, catch_unwind};

/// The profile text of `name` (null, empty and `auto` mean detect) for `image`.
fn pick(image: &[u8], name: *const c_char) -> Result<Board, String> {
    let name = if name.is_null() {
        "auto".to_owned()
    } else {
        // SAFETY: the caller passes a NUL-terminated string (header contract); null was handled above.
        unsafe { CStr::from_ptr(name) }.to_str().map_err(|_| "board name is not UTF-8".to_owned())?.to_owned()
    };
    if name.is_empty() || name == "auto" {
        return match Board::detect_embedded(image).map_err(|e| e.to_string())? {
            Decision::Matched(m) => embedded(&m.board).map_err(|e| e.to_string()),
            Decision::Ambiguous(ids) => Err(format!("several board profiles match: {}", ids.join(", "))),
            Decision::Unknown(why) => Err(why),
        };
    }
    // A name that is an existing file is a profile file (`emu.board/1` JSON, as `emu --board FILE`), so a host can
    // load a variant of an embedded profile (for example one with its boot stub switched off). Embedded ids never are files.
    let path = std::path::Path::new(&name);
    if path.extension().is_some_and(|e| e.eq_ignore_ascii_case("json")) && path.is_file() {
        return Board::load_file(path).map_err(|e| e.to_string());
    }
    embedded(&name).map_err(|e| e.to_string())
}

/// As `emu_load_flash` on a named board profile: `board` is an embedded id (`dell-up2718q`, `lg-27gl850`), the path of a
/// profile file ending in `.json`, `auto`, an
/// empty string or null (detect from the image). With `learn` nonzero the machine starts in register learn mode on an
/// empty table. An image of `flash.present` bytes or more (below 16 MiB) is padded to 16 MiB with its fill byte.
///
/// # Safety
/// `h` must be a live handle, `data` must point to `len` readable bytes, `board` must be null or NUL-terminated.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_load_flash_board(
    h: *mut EmuHandle,
    data: *const u8,
    len: usize,
    board: *const c_char,
    learn: i32,
) -> i32 {
    call(h, |handle| {
        // SAFETY: the caller guarantees `data` points to `len` readable bytes; null is rejected inside.
        let image = unsafe { in_slice(data, len) }?;
        let board = pick(image, board)?;
        let machine =
            if learn != 0 { Machine::learning_on_board(image, board) } else { Machine::from_board(image, board) }
                .map_err(|e| e.to_string())?;
        handle.machine = Some(machine);
        handle.eeprom = false;
        handle.hooks.clear();
        Ok(())
    })
}

fn copy_text(text: &str, buf: *mut c_char, cap: usize, needed: *mut usize) -> Result<(), String> {
    if needed.is_null() {
        return Err("null length pointer".into());
    }
    // SAFETY: `needed` is non-null and writable per the header contract.
    unsafe { *needed = text.len() + 1 };
    if cap == 0 && buf.is_null() {
        return Ok(());
    }
    if buf.is_null() || cap < text.len() + 1 {
        return Err(format!("buffer of {cap} bytes too small: {} needed", text.len() + 1));
    }
    // SAFETY: `buf` is non-null with at least `text.len() + 1` writable bytes (checked above).
    unsafe {
        std::ptr::copy_nonoverlapping(text.as_ptr(), buf.cast::<u8>(), text.len());
        *buf.add(text.len()) = 0;
    }
    Ok(())
}

/// Writes the id of the loaded machine's board profile (NUL-terminated) to `buf`; `*needed` is the size with the NUL.
/// With `cap` 0 and null `buf` only `*needed` is set.
///
/// # Safety
/// `h` must be a handle pointer; `buf` null or `cap` writable bytes; `needed` a writable `size_t`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_board_id(h: *mut EmuHandle, buf: *mut c_char, cap: usize, needed: *mut usize) -> i32 {
    with_machine(h, |m| copy_text(&m.board().id, buf, cap, needed))
}

/// Writes the id of the profile the image matches (NUL-terminated) as `emu_board_id` does; no match or several is
/// `EMU_ERR` with the reason in `emu_last_error(NULL)`.
///
/// # Safety
/// `data` must point to `len` readable bytes; `buf` null or `cap` writable bytes; `needed` a writable `size_t`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_detect_board(
    data: *const u8,
    len: usize,
    buf: *mut c_char,
    cap: usize,
    needed: *mut usize,
) -> i32 {
    let run = || {
        // SAFETY: as this function's contract.
        let result = unsafe { in_slice(data, len) }.and_then(|image| pick(image, std::ptr::null()));
        match result.and_then(|b| copy_text(&b.id, buf, cap, needed)) {
            Ok(()) => crate::EMU_OK,
            Err(e) => fail(&e),
        }
    };
    catch_unwind(AssertUnwindSafe(run)).unwrap_or(crate::EMU_PANIC)
}
