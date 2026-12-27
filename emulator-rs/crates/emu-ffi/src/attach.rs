//! Attachments: the input-signal scenario and the EEPROM.

use crate::handle::{EmuHandle, call, in_slice, out_slice};
use emu_devices::eeprom::I2cEeprom;
use emu_devices::inputsignal::displayport_4k60;

/// Scenario ids for [`emu_attach_signal`]. Append only; other ids (the HDMI scenarios) arrive with their code.
pub const EMU_SIGNAL_NONE: u32 = 0;
/// `DisplayPort` 4K60.
pub const EMU_SIGNAL_DP_4K60: u32 = 1;

/// Attaches the input-signal model `scenario` (0 detaches, 1 `DisplayPort` 4K60); an unknown id is an error and changes nothing.
///
/// # Safety
/// `h` must be a handle pointer from [`crate::emu_create`].
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_attach_signal(h: *mut EmuHandle, scenario: u32) -> i32 {
    call(h, |handle| {
        let m = handle.machine()?;
        match scenario {
            EMU_SIGNAL_NONE => m.detach_signal(),
            EMU_SIGNAL_DP_4K60 => m.attach_signal(&displayport_4k60()),
            other => return Err(format!("unknown signal scenario {other}")),
        }
        Ok(())
    })
}

/// Puts an I2C EEPROM on the GPIO bit-bang port, holding `image` (`len` must be 0x20000) or erased (null with `len == 0`).
/// Once per loaded machine.
///
/// # Safety
/// `h` must be a handle pointer; `image` must point to `len` readable bytes (or be null with `len == 0`).
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_attach_eeprom(h: *mut EmuHandle, image: *const u8, len: usize) -> i32 {
    call(h, |handle| {
        if handle.eeprom {
            return Err("an EEPROM is already attached".into());
        }
        // SAFETY: the caller guarantees `image` points to `len` readable bytes; null is rejected inside.
        let bytes = unsafe { in_slice(image, len) }?;
        let part =
            if len == 0 { I2cEeprom::default() } else { I2cEeprom::with_image(bytes).map_err(|e| e.to_string())? };
        handle.machine()?.attach_eeprom(part);
        handle.eeprom = true;
        Ok(())
    })
}

/// Copies the EEPROM contents into `buf` (`len` must equal the part size, 0x20000); error if none is attached.
///
/// # Safety
/// `h` must be a handle pointer; `buf` must point to `len` writable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu_read_eeprom(h: *mut EmuHandle, buf: *mut u8, len: usize) -> i32 {
    call(h, |handle| {
        // SAFETY: the caller guarantees `buf` points to `len` writable bytes; null is rejected inside.
        let out = unsafe { out_slice(buf, len) }?;
        let data = handle.machine()?.eeprom_data().ok_or("no EEPROM attached")?;
        if data.len() != len {
            return Err(format!("EEPROM buffer must be {} bytes, got {len}", data.len()));
        }
        out.copy_from_slice(&data);
        Ok(())
    })
}
