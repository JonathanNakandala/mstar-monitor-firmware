//! Quirk switches over the C ABI (appended to ABI 5: no version bump, Python probes with `hasattr`).
//!
//! The switch names are the field names of `emu_aeon_exec::Quirks` (`Quirks::NAMES`: `bg_bnf_is_vendor`, `mul_sets_high`, `bg_bf_is_13_bit`, `mtspr1_stores_to_memory`, `ext_insn`, `sr_flag_mirror`). Defaults are off except `bg_bnf_is_vendor`, `mul_sets_high` and `sr_flag_mirror` (V3), which are on.

use crate::handle::{EmuHandle, put, with_machine};
use std::ffi::{CStr, c_char};

fn name_of<'a>(name: *const c_char) -> Result<&'a str, String> {
    if name.is_null() {
        return Err("quirk name is null".to_owned());
    }
    // SAFETY: non-null, and the caller promises a NUL-terminated string that outlives the call.
    unsafe { CStr::from_ptr(name) }.to_str().map_err(|_| "quirk name is not UTF-8".to_owned())
}

fn unknown(name: &str) -> String {
    format!("unknown quirk {name:?} (see emu_ffi.h)")
}

/// Turns the quirk switch `name` on (`on != 0`) or off. An unknown name is an error.
///
/// # Safety
/// `h` must be a handle pointer; `name` a NUL-terminated string.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_set_quirk(h: *mut EmuHandle, name: *const c_char, on: u32) -> i32 {
    with_machine(h, |m| {
        let name = name_of(name)?;
        if m.cpu.quirks.set(name, on != 0) { Ok(()) } else { Err(unknown(name)) }
    })
}

/// Reads the quirk switch `name` into `*on` (0 or 1). An unknown name is an error.
///
/// # Safety
/// `h` must be a handle pointer; `name` a NUL-terminated string; `on` a writable `u32`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_get_quirk(h: *mut EmuHandle, name: *const c_char, on: *mut u32) -> i32 {
    with_machine(h, |m| {
        let name = name_of(name)?;
        let v = m.cpu.quirks.get(name).ok_or_else(|| unknown(name))?;
        // SAFETY: as this function's contract.
        unsafe { put(on, u32::from(v)) }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{EMU_ERR, EMU_OK, emu_create, emu_destroy, emu_load_flash};
    use std::ffi::CString;

    fn get(h: *mut EmuHandle, name: &str) -> (i32, u32) {
        let (c, mut on) = (CString::new(name).unwrap(), 9u32);
        // SAFETY: `h` is live; `c` is NUL terminated; `on` is writable.
        let status = unsafe { emu_get_quirk(h, c.as_ptr(), &raw mut on) };
        (status, on)
    }

    fn set(h: *mut EmuHandle, name: &str, on: u32) -> i32 {
        let c = CString::new(name).unwrap();
        // SAFETY: `h` is live; `c` is NUL terminated.
        unsafe { emu_set_quirk(h, c.as_ptr(), on) }
    }

    #[test]
    fn switches_default_round_trip_and_unknown_names_are_errors() {
        let h = emu_create();
        let image = vec![0u8; 16 << 20];
        // SAFETY: `h` is live and `image` is 16 MiB readable.
        assert_eq!(unsafe { emu_load_flash(h, image.as_ptr(), image.len()) }, EMU_OK);
        for name in [
            "bg_bnf_is_vendor",
            "mul_sets_high",
            "bg_bf_is_13_bit",
            "mtspr1_stores_to_memory",
            "ext_insn",
            "sr_flag_mirror",
        ] {
            let default = u32::from(matches!(name, "bg_bnf_is_vendor" | "mul_sets_high" | "sr_flag_mirror")); // on by default
            assert_eq!(get(h, name), (EMU_OK, default), "{name} default");
            assert_eq!(set(h, name, 1 - default), EMU_OK);
            assert_eq!(get(h, name), (EMU_OK, 1 - default));
            assert_eq!(set(h, name, default), EMU_OK);
            assert_eq!(get(h, name), (EMU_OK, default));
        }
        assert_eq!(set(h, "bg_bf", 1), EMU_ERR);
        assert_eq!(get(h, "nope").0, EMU_ERR);
        // SAFETY: a null name is refused, not dereferenced.
        assert_eq!(unsafe { emu_set_quirk(h, std::ptr::null(), 1) }, EMU_ERR);
        // SAFETY: `h` is live.
        assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
    }
}
