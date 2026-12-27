//! `emu_register_callback`: registration checks, a device served through the memory map, and the re-entrancy refusal.

use super::*;
use crate::handle::call;
use emu_core::{Addr, Width};
use std::ffi::c_void;

const FLASH: usize = 16 << 20;
const BASE: u32 = 0xa010_0000;

#[derive(Default)]
struct Device {
    writes: Vec<(u32, u32, u32)>,
    handle: usize,
    reentry: Vec<i32>,
}

unsafe extern "C" fn serve(ctx: *mut c_void, addr: u32, size: u32, is_write: i32, value: *mut u32) -> i32 {
    // SAFETY: the tests pass a pointer to a live `Device` as `ctx` and a writable `value`.
    let (device, value) = unsafe { (&mut *ctx.cast::<Device>(), &mut *value) };
    if addr == BASE + 0xFF {
        return 7;
    }
    if is_write != 0 {
        device.writes.push((addr, size, *value));
    } else {
        *value = 0x1234_5678 + addr - BASE;
        // A callback calling the library: must be refused, not alias the running call.
        let h = device.handle as *mut EmuHandle;
        // SAFETY: `h` is a live handle of this thread; the refusal happens before it is dereferenced.
        device.reentry.push(unsafe { emu_step(h, 1) });
        // SAFETY: as above.
        device.reentry.push(unsafe { emu_destroy(h) });
    }
    0
}

fn loaded() -> *mut EmuHandle {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live and `image` is FLASH readable bytes.
    assert_eq!(unsafe { emu_load_flash(h, image.as_ptr(), image.len()) }, EMU_OK);
    h
}

#[test]
fn registration_is_checked() {
    let h = loaded();
    let ctx = std::ptr::null_mut();
    // SAFETY: `h` is live; the rejected registrations never store the function.
    unsafe {
        assert_eq!(emu_register_callback(h, BASE, 0, Some(serve), ctx), EMU_ERR);
        assert_eq!(emu_register_callback(h, 0x1000, 16, Some(serve), ctx), EMU_ERR);
        assert_eq!(emu_register_callback(h, 0xafff_fff0, 0x20, Some(serve), ctx), EMU_ERR);
        assert_eq!(emu_register_callback(h, BASE, 16, None, ctx), EMU_ERR);
        assert_eq!(emu_register_callback(std::ptr::null_mut(), BASE, 16, Some(serve), ctx), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[test]
fn device_is_served_and_reentry_is_refused() {
    let h = loaded();
    let mut device = Box::new(Device { handle: h as usize, ..Device::default() });
    let ctx = std::ptr::from_mut::<Device>(&mut device).cast::<c_void>();
    // SAFETY: `h` is live; `device` outlives the handle (destroyed below before the box drops).
    assert_eq!(unsafe { emu_register_callback(h, BASE, 0x100, Some(serve), ctx) }, EMU_OK);
    // The accesses are made the way a running program makes them: through the machine, inside a library call.
    let status = call(h, |handle| {
        let m = handle.machine()?;
        let read = m.map.read(Addr::new(BASE + 4), Width::Word).map_err(|e| e.to_string())?;
        assert_eq!(read, 0x1234_567C);
        let byte = m.map.read(Addr::new(BASE + 2), Width::Byte).map_err(|e| e.to_string())?;
        assert_eq!(byte, 0x7A, "a byte read is masked to a byte");
        m.map.write(Addr::new(BASE + 8), Width::Half, 0xBEEF).map_err(|e| e.to_string())?;
        let refused = m.map.read(Addr::new(BASE + 0xFF), Width::Byte).unwrap_err().to_string();
        assert!(refused.contains("status 7"), "{refused}");
        Ok(())
    });
    assert_eq!(status, EMU_OK);
    assert_eq!(device.writes, vec![(BASE + 8, 2, 0xBEEF)]);
    assert_eq!(device.reentry, vec![EMU_ERR, EMU_ERR, EMU_ERR, EMU_ERR], "emu_step and emu_destroy from the callback");
    // SAFETY: the handle is still live (the refused destroy did nothing) and this is its one real destroy.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn set_flash_swaps_the_chip_and_refuses_a_wrong_size() {
    let h = loaded();
    let mut image = vec![0u8; FLASH];
    image[0x100] = 0x5A;
    // SAFETY: `h` is live and `image` is FLASH readable bytes.
    assert_eq!(unsafe { emu_set_flash(h, image.as_ptr(), image.len()) }, EMU_OK);
    let mut got = [0u8; 1];
    // SAFETY: `h` is live and `got` is one writable byte.
    assert_eq!(unsafe { emu_read_mem(h, 0x100, got.as_mut_ptr(), 1) }, EMU_OK);
    assert_eq!(got, [0x5A]);
    // SAFETY: `h` is live and the short image is 4 readable bytes.
    assert_eq!(unsafe { emu_set_flash(h, image.as_ptr(), 4) }, EMU_ERR);
    // SAFETY: first destroy of a live handle.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn unregistering_takes_the_callback_devices_off_again() {
    let h = loaded();
    let mut device = Box::new(Device { handle: h as usize, ..Device::default() });
    let ctx = std::ptr::from_mut::<Device>(&mut device).cast::<c_void>();
    let mut removed = 99u32;
    // SAFETY: `h` is live; `device` outlives the handle; `removed` is writable.
    unsafe {
        assert_eq!(emu_unregister_callbacks(h, &raw mut removed), EMU_OK);
        assert_eq!(removed, 0, "nothing to remove yet; the machine's own ports are not counted");
        assert_eq!(emu_register_callback(h, BASE, 0x100, Some(serve), ctx), EMU_OK);
        assert_eq!(emu_register_callback(h, BASE + 0x200, 4, Some(serve), ctx), EMU_OK);
    }
    let read = |at: u32| {
        let mut out = Err(String::new());
        call(h, |handle| {
            out = handle.machine()?.map.read(Addr::new(at), Width::Word).map_err(|e| e.to_string());
            Ok(())
        });
        out
    };
    assert_eq!(read(BASE + 4), Ok(0x1234_567C));
    // SAFETY: `h` is live; a null `removed` is allowed.
    unsafe {
        assert_eq!(emu_unregister_callbacks(h, &raw mut removed), EMU_OK);
        assert_eq!(removed, 2);
    }
    assert!(read(BASE + 4).is_err(), "the address falls back to the strict table, which does not know it");
    // SAFETY: the handle is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}
