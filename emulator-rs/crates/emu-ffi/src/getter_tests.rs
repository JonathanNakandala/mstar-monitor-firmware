//! The getters, the register table calls and the scoped hook, on a synthetic image (no firmware needed).
//!
//! Same code as `observer_tests`: `nop` at `CODE`, `bg.movhi r11,0x54` at `MOVHI`, `bt.jr r9` at `RETURN`.

use super::*;
use std::ffi::{CStr, c_void};

const FLASH: usize = 16 << 20;
const CODE: u32 = 0x0200_0000;
const MOVHI: u32 = CODE + 3;
const SCRATCH: u32 = CODE + 0x100;
const FUNCTION: [u8; 9] = [0, 0, 0, 0xc1, 0x60, 0x0a, 0x81, 0x85, 0x29];
// A register no table row names (hook-added rows must not collide with the machine's).
const HOST_REG: u32 = 0xA000_7FF1;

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

fn run(h: *mut EmuHandle) -> i32 {
    let (mut ret, mut reason) = (0, 0);
    // SAFETY: `h` is live; the outputs are valid.
    unsafe { emu_call(h, CODE, std::ptr::null(), 0, std::ptr::null(), 0, 1000, &raw mut ret, &raw mut reason) }
}

macro_rules! table {
    ($h:expr, $f:ident, $t:ty) => {{
        let mut n = 0usize;
        // SAFETY: `$h` is live; a null buffer with cap 0 asks the size (EMU_ERR unless empty; the count is set).
        let asked = unsafe { $f($h, std::ptr::null_mut(), 0, &raw mut n) };
        assert_eq!(asked, if n == 0 { EMU_OK } else { EMU_ERR });
        let mut rows = vec![<$t>::default(); n];
        // SAFETY: `rows` holds `n` writable entries.
        assert_eq!(unsafe { $f($h, rows.as_mut_ptr(), n, &raw mut n) }, EMU_OK);
        rows
    }};
}

#[test]
fn getters_report_phases_flash_reads_and_executed_keys() {
    let h = loaded();
    let ms = table!(h, emu_milestones, EmuMilestone);
    assert_eq!((ms.len(), ms[0].icount, &ms[0].name[..6]), (1, 0, &b"stage1"[..]));
    assert!(table!(h, emu_flash_reads, EmuFlashRead).is_empty());
    assert!(table!(h, emu_executed_keys, EmuExecKey).iter().all(|k| k.address != MOVHI), "nothing ran yet");
    assert_eq!(run(h), EMU_OK, "{}", error_of(h));
    let keys = table!(h, emu_executed_keys, EmuExecKey);
    let movhi = keys.iter().find(|k| k.address == MOVHI).expect("the movhi ran");
    assert_eq!((movhi.len, movhi.raw), (4, 0xC160_0A81), "the bytes, first one highest");
    let mut tiny: [EmuMilestone; 0] = [];
    let mut n = 0usize;
    // SAFETY: `h` is live; a zero-capacity buffer is refused after the count is stored.
    assert_eq!(unsafe { emu_milestones(h, tiny.as_mut_ptr(), 0, &raw mut n) }, EMU_ERR);
    assert_eq!(n, 1, "the total is still reported");
    // SAFETY: `h` is live.
    assert_eq!(unsafe { emu_destroy(h) }, EMU_OK);
}

#[test]
fn the_register_table_can_be_read_added_to_and_trimmed() {
    let h = loaded();
    let rows = table!(h, emu_table_read, EmuTableRow);
    assert!(rows.len() > 1000 && rows.windows(2).all(|w| w[0].address < w[1].address));
    assert!(rows.iter().all(|r| r.flags & (EMU_TABLE_READ | EMU_TABLE_WRITE) != 0));
    assert!(rows.iter().all(|r| r.address != HOST_REG));
    let (mut added, mut had) = (9u32, 9u32);
    // SAFETY (all below): `h` is live; the text is NUL terminated; the outputs are valid.
    unsafe {
        assert_eq!(emu_table_add(h, HOST_REG, EMU_TABLE_READ, c"host".as_ptr(), &raw mut added), EMU_OK);
        assert_eq!(added, 1);
        assert_eq!(emu_table_add(h, HOST_REG, EMU_TABLE_READ, c"host".as_ptr(), &raw mut added), EMU_OK);
        assert_eq!(added, 0, "already there");
        assert_eq!(emu_table_add(h, HOST_REG + 1, 0, c"host".as_ptr(), &raw mut added), EMU_ERR, "no access bits");
        assert_eq!(emu_table_add(h, HOST_REG + 1, 1, std::ptr::null(), &raw mut added), EMU_ERR, "no phase");
    }
    let rows = table!(h, emu_table_read, EmuTableRow);
    let mine = rows.iter().find(|r| r.address == HOST_REG).expect("added row");
    assert_eq!((mine.flags, &mine.phase[..4]), (EMU_TABLE_READ, &b"host"[..]));
    // SAFETY: `h` is live; `had` is valid.
    unsafe {
        assert_eq!(emu_table_remove(h, HOST_REG, &raw mut had), EMU_OK);
        assert_eq!(had, 1);
        assert_eq!(emu_table_remove(h, HOST_REG, &raw mut had), EMU_OK);
        assert_eq!(had, 0);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}

#[derive(Default)]
struct Seen {
    read: [u8; 4],
    loaded: u32,
    table_had: (u32, u32),
    table_after: u32,
    stale: Vec<i32>,
    scope: usize,
    now_ok: bool,
}

unsafe extern "C" fn scoped(ctx: *mut c_void, _regs: *mut u32, _pc: *mut u32, scope: *mut EmuHookScope) -> u32 {
    // SAFETY: the test passes a live `Seen` as `ctx`.
    let seen = unsafe { &mut *ctx.cast::<Seen>() };
    seen.scope = scope as usize;
    let (mut added, mut present, mut word) = (9u32, 9u32, 0u32);
    // SAFETY: `scope` is the running hook's; buffers and out-pointers are valid; the text is NUL terminated.
    unsafe {
        assert_eq!(emu_hook_read(scope, CODE, seen.read.as_mut_ptr(), 4), EMU_OK);
        assert_eq!(emu_hook_write(scope, SCRATCH, [0x11u8, 0x22, 0x33, 0x44].as_ptr(), 4), EMU_OK);
        assert_eq!(emu_hook_store(scope, SCRATCH + 8, 4, 0xCAFE_F00D), EMU_OK);
        assert_eq!(emu_hook_load(scope, SCRATCH, 2, &raw mut word), EMU_OK);
        seen.loaded = word;
        seen.now_ok = emu_hook_now(scope, &raw mut word) == EMU_OK;
        assert_eq!(emu_hook_load(scope, SCRATCH, 3, &raw mut word), EMU_ERR, "width 3");
        assert_eq!(emu_hook_write(scope, 0x100, [1u8].as_ptr(), 1), EMU_ERR, "flash is read-only");
        assert_eq!(emu_hook_table_has(scope, HOST_REG, &raw mut present), EMU_OK);
        seen.table_had.0 = present;
        assert_eq!(emu_hook_table_add(scope, HOST_REG, EMU_TABLE_READ, c"host".as_ptr(), &raw mut added), EMU_OK);
        assert_eq!(emu_hook_table_has(scope, HOST_REG, &raw mut present), EMU_OK);
        seen.table_had.1 = present;
        seen.stale.push(emu_hook_table_remove(std::ptr::null_mut(), HOST_REG));
        seen.stale.push(emu_hook_table_remove(scope.wrapping_byte_add(8), HOST_REG));
        assert_eq!(emu_hook_table_remove(scope, HOST_REG), EMU_OK);
        assert_eq!(emu_hook_table_has(scope, HOST_REG, &raw mut present), EMU_OK);
        seen.table_after = present;
    }
    EMU_HOOK_RUN
}

#[test]
fn a_scoped_hook_reads_and_writes_memory_and_the_table_and_the_scope_dies_with_it() {
    let h = loaded();
    let mut seen = Seen::default();
    // SAFETY: `h` is live; `seen` outlives the handle.
    assert_eq!(unsafe { emu_add_hook_scoped(h, MOVHI, Some(scoped), (&raw mut seen).cast()) }, EMU_OK);
    assert_eq!(run(h), EMU_OK, "{}", error_of(h));
    assert_eq!(seen.read, [0, 0, 0, 0xc1]);
    assert_eq!(seen.loaded, 0x2211, "a half-word load of what the hook wrote");
    assert_eq!((seen.table_had, seen.table_after), ((0, 1), 0));
    assert_eq!(seen.stale, vec![EMU_ERR; 2], "null and shifted scopes are refused");
    assert!(seen.now_ok, "emu_hook_now answered inside the hook");
    assert!(table!(h, emu_dma_log, EmuDmaEntry).is_empty(), "no DMA yet on the synthetic image");
    assert!(table!(h, emu_wild_reads, EmuWild).is_empty());
    assert_eq!(
        table!(h, emu_wild_allowed, EmuWild).len(),
        4,
        "the zero image has no second slot: the probe is allowed"
    );
    let mut back = [0u8; 12];
    // SAFETY: `h` is live; `back` is 12 writable bytes.
    assert_eq!(unsafe { emu_read_mem(h, SCRATCH, back.as_mut_ptr(), 12) }, EMU_OK);
    assert_eq!(&back[..4], &[0x11, 0x22, 0x33, 0x44]);
    assert_eq!(&back[8..], &0xCAFE_F00Du32.to_le_bytes());
    // After the run the scope pointer is dead.
    let mut word = 0;
    // SAFETY: the pointer is only compared with the active scope, never dereferenced when it does not match.
    let status = unsafe { emu_hook_load(seen.scope as *mut EmuHookScope, SCRATCH, 1, &raw mut word) };
    assert_eq!(status, EMU_ERR);
    assert!(error_of(std::ptr::null()).contains("running hook"), "{}", error_of(std::ptr::null()));
    // The plain library stays refused inside a scoped hook too: same busy flag as emu_add_hook.
    // SAFETY: `h` is live.
    unsafe {
        assert_eq!(emu_remove_hook(h, MOVHI), EMU_OK, "emu_remove_hook removes a scoped hook");
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}
