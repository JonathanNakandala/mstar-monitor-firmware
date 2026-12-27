//! The observer functions through the C ABI, on the stock firmware (skipped without the flash dump).
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use super::*;
use crate::{EMU_ERR, EMU_OK, emu_create, emu_destroy, emu_load_flash, emu_step};
use emu_testkit::repo_file;

fn stock() -> Option<*mut EmuHandle> {
    let image = emu_core::dump::read(repo_file("firmware-library/UP2718Q-full-1.bin")?).ok()?;
    let h = emu_create();
    // SAFETY: `h` is live and `image` is readable for its length.
    assert_eq!(unsafe { emu_load_flash(h, image.as_ptr(), image.len()) }, EMU_OK);
    Some(h)
}

#[test]
fn watch_trace_registers_and_executed_set_through_the_abi() {
    let Some(h) = stock() else { return };
    let (mut id, mut count, mut total) = (0u32, 0usize, 0u64);
    // SAFETY (whole block): `h` is live; every buffer is as long as stated and every out-pointer is writable.
    unsafe {
        assert_eq!(emu_watch_add(h, 0xA000_0000, 0, 3, EMU_WATCH_LOG, &raw mut id), EMU_ERR, "empty range");
        assert_eq!(emu_watch_add(h, 0xA000_0000, 0x0100_0000, 3, 7, &raw mut id), EMU_ERR, "unknown action");
        assert_eq!(emu_watch_add(h, 0xA000_0000, 0x0100_0000, EMU_WATCH_WRITE, EMU_WATCH_STOP, &raw mut id), EMU_OK);
        assert_ne!(id, 0);
        assert_eq!(emu_reglog_enable(h, 1), EMU_OK);
        assert_eq!(emu_trace_start(h, 50), EMU_OK);
        assert_eq!(emu_step(h, 20_000), EMU_OK);

        let mut stop = EmuWatchHit::default();
        let mut present = 0u32;
        assert_eq!(emu_watch_stop(h, &raw mut stop, &raw mut present), EMU_OK);
        assert_eq!((present, stop.id, stop.kind, stop.flags & EMU_HIT_STOPPED, stop.seq), (1, id, 1, 1, 1));
        assert_eq!(stop.pc, 0x100, "the first block starts at the reset address");

        assert_eq!(
            emu_watch_hits(h, std::ptr::null_mut(), 0, &raw mut count, &raw mut total),
            EMU_ERR,
            "asks the size"
        );
        assert!(count >= 1 && total >= 1);
        let mut hits = vec![EmuWatchHit::default(); count];
        assert_eq!(emu_watch_hits(h, hits.as_mut_ptr(), count, &raw mut count, std::ptr::null_mut()), EMU_OK);
        assert_eq!(hits[0], stop);
        assert_eq!(emu_watch_clear_hits(h), EMU_OK);
        assert_eq!(emu_watch_remove(h, id), EMU_OK);
        assert_eq!(emu_step(h, 20_000), EMU_OK, "without the watch the run goes on");

        let mut recs = vec![EmuTraceRec::default(); 50];
        assert_eq!(emu_trace_read(h, recs.as_mut_ptr(), recs.len(), &raw mut count, &raw mut total), EMU_OK);
        assert_eq!((count, total >= 50), (50, true), "capped at 50");
        assert_eq!((recs[0].seq, recs[0].kind, recs[0].phase, recs[0].flags), (1, 1, 0, EMU_TRACE_VALUE));
        assert_eq!(recs[0].address, stop.addr, "the first register access is the watched store");
        assert_eq!(
            emu_watch_hits(h, std::ptr::null_mut(), 0, &raw mut count, std::ptr::null_mut()),
            EMU_OK,
            "none left"
        );

        assert_eq!(emu_reglog_read(h, std::ptr::null_mut(), 0, &raw mut count), EMU_ERR);
        let mut used = vec![EmuRegUse::default(); count];
        assert_eq!(emu_reglog_read(h, used.as_mut_ptr(), count, &raw mut count), EMU_OK);
        assert!(used.windows(2).all(|w| w[0].address < w[1].address), "sorted");
        assert!(used.iter().all(|r| r.reads + r.writes > 0 && (0xA000_0000..0xA100_0000).contains(&r.address)));

        assert_eq!(emu_executed_read(h, std::ptr::null_mut(), 0, &raw mut count), EMU_ERR);
        let mut addresses = vec![0u32; count];
        assert_eq!(emu_executed_read(h, addresses.as_mut_ptr(), count, &raw mut count), EMU_OK);
        assert!(count > 100 && addresses.windows(2).all(|w| w[0] < w[1]), "sorted distinct");
        assert_eq!(addresses[0], 0x100, "execution started at the reset address");

        assert_eq!(emu_watch_remove(h, id), EMU_ERR, "already removed");
        assert_eq!(emu_trace_start(h, 0), EMU_OK);
        assert_eq!(emu_executed_track(h, 0), EMU_OK);
        assert_eq!(emu_destroy(h), EMU_OK);
    }
}
