//! The data-cache checker (`docs/dcache.md`) on the stock Dell. Ignored tier: boots
//! `firmware-library/UP2718Q-full-1.bin`; skips with a message when it is absent.
#![allow(clippy::unwrap_used)]

mod common;

use emu_machine::events::Schedule;
use emu_machine::{DcacheConfig, DcacheReport, Machine};

/// The firmware's `flush_range(address, length)`: flush and invalidate, four ways, then `syncwritebuffer`.
const FLUSH_RANGE: u32 = 0x002d_f09c;
/// `bt.jr r9` in the image, at the end of that routine: its two bytes make the routine return at once.
const RETURN: u32 = 0x002d_f108;

/// Boots with the checker on from power-on and the 2D engine attached, then runs `ticks`.
fn run(without_flush: bool, ticks: u32) -> Option<DcacheReport> {
    let flash = common::stock_image()?;
    let mut m = Machine::from_flash(&flash).unwrap();
    m.attach_ge();
    m.start_dcache(DcacheConfig::default());
    m.run_until(&[FLUSH_RANGE], 400_000_000).unwrap();
    assert_eq!(m.cpu.pc, FLUSH_RANGE, "the application calls the flush routine");
    if without_flush {
        let ret = m.read_memory(RETURN, 2).unwrap();
        m.write_memory(FLUSH_RANGE, &ret).unwrap();
    }
    m.run_ticks(ticks, 2_000_000_000).unwrap();
    if !without_flush {
        walk_menus(&mut m);
    }
    m.stop_dcache()
}

/// Opens the key bar and the main menu and moves in it, so that the engine draws.
fn walk_menus(m: &mut Machine) {
    m.attach_events(&Schedule::default()).unwrap();
    for key in ["menu", "menu", "button3", "menu", "button3", "menu"] {
        m.post_event(&format!("key_press_{key}")).unwrap();
        m.run_ticks(100, 2_000_000_000).unwrap();
        m.post_event("key_release_all").unwrap();
        m.run_ticks(1_500, 2_000_000_000).unwrap();
    }
}

#[test]
#[ignore = "boots the stock dump"]
fn stock_is_quiet_and_a_removed_flush_is_caught() {
    let Some(stock) = run(false, 2_000) else { return };
    assert!(stock.findings.is_empty(), "{}", stock.text());
    assert!(stock.traffic.contains_key("bdma") && stock.cpu_accesses.1 > 0, "{}", stock.text());
    assert!(stock.discarded_by_cache_init > 0, "the boot hand-over is counted, not reported");
    let broken = run(true, 2_000).unwrap();
    println!("stock:\n{}flush removed:\n{}", stock.text(), broken.text());
    assert!(broken.findings.iter().any(|f| f.kind.name() == "unflushed_read" && f.by == "bdma"), "{}", broken.text());
}
