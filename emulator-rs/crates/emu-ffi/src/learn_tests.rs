//! The learn-mode calls on a synthetic image (no firmware needed).

use super::*;

const FLASH: usize = 16 << 20;
const REG: u32 = 0xA000_0010;

macro_rules! rows {
    ($h:expr, $f:ident, $t:ty) => {{
        let mut n = 0usize;
        // SAFETY: `$h` is live; a null buffer with cap 0 asks the size.
        let asked = unsafe { $f($h, std::ptr::null_mut(), 0, &raw mut n) };
        assert_eq!(asked, if n == 0 { EMU_OK } else { EMU_ERR });
        let mut rows = vec![<$t>::default(); n];
        // SAFETY: `rows` holds `n` writable entries.
        assert_eq!(unsafe { $f($h, rows.as_mut_ptr(), n, &raw mut n) }, EMU_OK);
        rows
    }};
}

fn mode(h: *mut EmuHandle) -> u32 {
    let mut on = 9u32;
    // SAFETY: `h` is live; `on` is writable.
    assert_eq!(unsafe { emu_learn_mode(h, &raw mut on) }, EMU_OK);
    on
}

#[test]
fn learn_mode_is_off_by_default_and_on_after_the_learn_load() {
    let h = emu_create();
    let image = vec![0u8; FLASH];
    // SAFETY: `h` is live and `image` is FLASH readable bytes.
    unsafe {
        assert_eq!(emu_load_flash(h, image.as_ptr(), image.len()), EMU_OK);
        assert_eq!(mode(h), 0);
        assert_eq!(emu_write_mem(h, REG, [1u8].as_ptr(), 1), EMU_ERR, "strict stops on an unknown register");
        assert_eq!(emu_load_flash_learn(h, image.as_ptr(), image.len()), EMU_OK);
    }
    assert_eq!(mode(h), 1);
    assert!(rows!(h, emu_learned_read, EmuTableRow).is_empty(), "the table starts empty");
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_write_mem(h, REG, [1u8].as_ptr(), 1) }, EMU_OK);
    let learned = rows!(h, emu_learned_read, EmuTableRow);
    assert_eq!(learned.len(), 1);
    assert_eq!((learned[0].address, learned[0].flags, &learned[0].phase[..6]), (REG, EMU_TABLE_WRITE, &b"stage1"[..]));
    let used = rows!(h, emu_used_read, EmuUsedRow);
    assert_eq!(used, vec![EmuUsedRow { address: REG, flags: EMU_TABLE_WRITE }]);
    assert_eq!(rows!(h, emu_table_read, EmuTableRow).len(), 1, "the table getter sees the learned row");
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn learn_calls_without_a_machine_are_errors() {
    let h = emu_create();
    let mut on = 0u32;
    // SAFETY: `h` is live; `on` is writable.
    unsafe {
        assert_eq!(emu_learn_mode(h, &raw mut on), EMU_ERR);
        assert_eq!(emu_load_flash_learn(h, std::ptr::null(), 0), EMU_ERR);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}
