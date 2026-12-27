//! The open points of for the KTC M27P20 and Cooler Master GP27U local-dimming path. Tags: [C] seen in a run
//! of these tests or in decoded code, [I] inferred, [A] assumption, [U] unknown. Images come from the git-ignored firmware
//! library; every test skips with a message when one is absent.
//!
//! * the GP27U lock byte 0x449e1e: set by the front-end hello, released only by input-state code that never runs here;
//! * the output curve: one table per mode in the image (both products use mode 3), not a device state;
//! * the temporal stage: a blend whose coefficient depends on the jump of the frame average;
//! * the statistics format: `ld_setup_statistics` programs `2E:3F` = 1 (2-byte records) on both products.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::unreadable_literal)]

mod sibling_led_rig;
use emu_machine::cache::{self, BootTarget};
use emu_machine::{Machine, WATCH_WRITE, WatchAction, embedded};
use sibling_led_rig::*;
use std::cell::RefCell;
use std::rc::Rc;

/// The board's machine after `steps` instructions from reset (a cached boot: `docs/snapshot_cache.md`).
fn booted(spec: &Spec, steps: u64) -> Option<Machine> {
    // The pre-peer timeline these tests pin: the PM peer is switched off.
    let board = embedded(spec.board).unwrap().without_pm_peer();
    Some(cache::boot_cached(&image(spec.fragment)?, &board, &BootTarget::Steps(steps)).unwrap().machine)
}

/// Values stored to `addr` between the current point and `n` more instructions, as (instruction count, value).
fn stores(m: &mut Machine, addr: u32, n: u64) -> Vec<u64> {
    m.clear_watch_hits();
    let id = m.add_watch(addr, 1, WATCH_WRITE, WatchAction::Log).unwrap();
    m.step(n).unwrap();
    let hits = m.watch_hits().iter().filter(|h| h.id == id).map(|h| u64::from(h.value.unwrap())).collect();
    m.remove_watch(id);
    hits
}

#[test]
fn gp27u_lock_byte_is_never_released_after_the_hello_and_the_ktc_times_it_out() {
    let Some(mut m) = booted(&GP27U, 200_000_000) else { return };
    assert_eq!(m.read_memory(0x449e1e, 1).unwrap(), [1], "set by 0x23cc5c(1, 0) [C]");
    assert!(stores(&mut m, 0x449e1e, 300_000_000).is_empty(), "no store of any kind in 300 M more instructions [C]");
    let Some(mut k) = booted(&KTC, 100_000_000) else { return };
    let zeros = stores(&mut k, 0x43b05e, 200_000_000);
    // The KTC input task (0x26b45a) counts a byte down once per tick flag and stores 0 when it wraps (about every
    // 18 M instructions); the GP27U build of that task (0x26c059) has no such block [C: both decoded].
    assert!(zeros.iter().filter(|v| **v == 0).count() >= 8 && zeros.iter().all(|v| *v <= 1), "{zeros:?}");
}

#[test]
fn gp27u_reset_function_clears_the_lock() {
    let Some(mut m) = booted(&GP27U, 200_000_000) else { return };
    // 0x279de8 is `set_lock(0)`. The function then goes on to the HDMI receiver registers; it stopped at 0xa02e6c55
    // until this project added the reviewed receiver 2 and 3 rows, and now returns [C].
    m.call(0x279db0, &[], &[], 60_000_000).unwrap();
    assert_eq!(m.read_memory(0x449e1e, 1).unwrap(), [0]);
}

#[test]
fn gp27u_ddc_bracket_releases_the_lock_and_ld_tick_builds_a_frame_without_a_poke() {
    // The release is firmware-executed (DDC `CC 32 00 00`, a no-op LUT upload whose bracket runs `set_lock(1)`
    // then `set_lock(0)`), not a write by the harness. Real-hardware timing of the release is [U].
    let Some(mut rig) = Rig::new(&GP27U) else { return };
    assert_eq!(rig.m.read_memory(0x449e1e, 1).unwrap(), [1], "stock boot: set by the hello [C]");
    rig.run(&level(255), 4);
    assert_eq!(rig.wire.borrow().frames.len(), 0, "locked: ld_tick drops the pending flag, no frame [C]");
    rig.release(); // asserts the byte reads 0 afterwards
    assert!(rig.run(&level(255), 24) >= 10, "ld_tick builds frames once the lock is 0");
    let w = rig.wire.borrow();
    for f in &w.frames[1..] {
        check_frame(&GP27U, f);
    }
    assert!(zone_bytes(&rig.last()).iter().all(|b| *b == 0xFF));
}

/// The table pointers of the curve stage (`cfg + array + 4 * mode`) and the entry of the curve function.
fn curve_tables(spec: &'static Spec, cfg_ptr: u32, array: u32, entry: u32, wide: bool) -> Option<(u32, Vec<Vec<u32>>)> {
    let mut rig = Rig::released(spec)?;
    let seen: Rc<RefCell<u32>> = Rc::default();
    let s = Rc::clone(&seen);
    rig.m.add_call_hook(entry, move |r, _| {
        *s.borrow_mut() = r[4];
        Ok(0)
    });
    rig.run(&level(64), 6);
    let cfg = u32::from_le_bytes(rig.m.read_memory(cfg_ptr, 4).unwrap().try_into().unwrap());
    let mut selected = 99;
    let mut curves = vec![];
    for i in 0..7u32 {
        let p = u32::from_le_bytes(rig.m.read_memory(cfg + array + 4 * i, 4).unwrap().try_into().unwrap());
        selected = if p == *seen.borrow() { i } else { selected };
        let d = rig.m.read_memory(p, 520).unwrap();
        curves.push(
            [1usize, 16, 32, 64, 128, 255]
                .iter()
                .map(|k| if wide { u32::from(u16::from_le_bytes([d[2 * k], d[2 * k + 1]])) } else { u32::from(d[*k]) })
                .collect(),
        );
    }
    Some((selected, curves))
}

#[test]
fn output_curve_is_the_mode_3_table_of_the_image_on_both_products() {
    // KTC: 8-bit tables, 256 entries, at cfg + 0x124 + 4 * mode; GP27U: 16-bit, 257 entries, at cfg + 0x164 + 4 * mode.
    let Some((ktc_mode, ktc)) = curve_tables(&KTC, 0x439f74, 0x124, 0x2b816c, false) else { return };
    let Some((gp_mode, gp)) = curve_tables(&GP27U, 0x448d3c, 0x164, 0x2bff05, true) else { return };
    assert_eq!((ktc_mode, gp_mode), (3, 3), "the mode index is a field of a 2E register that the config writes [C]");
    assert_eq!(ktc[3], [2, 17, 24, 40, 90, 255], "KTC mode 3: gamma-like, 128 -> 90 [C]");
    assert_eq!(gp[3], [771, 11051, 22102, 44204, 65535, 65535], "GP27U mode 3: gain 2.6875 up to input 96 [C]");
    assert_eq!(gp[0], [257, 4112, 8224, 16448, 32896, 65535], "GP27U mode 0 is the identity (v * 257) [C]");
    assert_eq!(ktc[0], [1, 16, 32, 64, 128, 255], "KTC mode 0 is the identity [C]");
}

#[test]
fn temporal_stage_bypasses_big_jumps_of_the_frame_average_and_smooths_small_ones() {
    let Some(mut rig) = Rig::released(&GP27U) else { return };
    // The coefficient function 0x2bfe96(arg, change, upper, lower): the blend weight of the old value is `arg` (rise 0x40,
    // fall 0xf6) for a change of the frame average below `lower`, 0 above `upper`, linear between [C: logged].
    let log: Rc<RefCell<Vec<[u32; 4]>>> = Rc::default();
    let l = Rc::clone(&log);
    rig.m.add_call_hook(0x2bfe96, move |r, _| {
        l.borrow_mut().push([r[3], r[4], r[5], r[6]]);
        Ok(0)
    });
    rig.run(&level(20), 30);
    log.borrow_mut().clear();
    let mut up = vec![];
    for _ in 0..10 {
        rig.run(&level(32), 1);
        up.push(zone_bytes(&rig.last())[100]);
    }
    // 20 -> 32 is a change of 12 * 256 = 0xc00 < 0x1400: smoothed, rise weight 0x40 of 256 on the old value.
    assert!(
        log.borrow().iter().any(|a| a[0] == 0x40 && a[1] == 0 && a[2] == 0x3600 && a[3] == 0x1400),
        "{:x?}",
        log.borrow()
    );
    assert!(
        up.windows(2).all(|w| w[0] <= w[1]) && up.iter().filter(|v| **v != up[0] && **v != up[9]).count() >= 2,
        "{up:02x?}"
    );
    // 0 -> 255 changes the average by 0xff00 >= 0x3600: weight 0, no smoothing (the 'unsmoothed step').
    let Some(mut rig) = Rig::released(&GP27U) else { return };
    let l = Rc::clone(&log);
    rig.m.add_call_hook(0x2bfe96, move |r, _| {
        l.borrow_mut().push([r[3], r[4], r[5], r[6]]);
        Ok(0)
    });
    rig.run(&level(0), 30);
    log.borrow_mut().clear();
    let mut big = vec![];
    for _ in 0..6 {
        rig.run(&level(255), 1);
        big.push(zone_bytes(&rig.last())[100]);
    }
    assert!(big.iter().all(|v| *v == 0 || *v == 0xFF), "{big:02x?}");
    assert!(log.borrow().iter().any(|a| a[1] == 0xff00), "{:x?}", log.borrow());
}

#[test]
fn setup_statistics_programs_the_two_byte_record_format_on_both_products() {
    // `2E:3F` helpers: KTC set_bit1 0x239eba / set_bit0 0x239eca / getters 0x239a62 (bit 1), 0x239a7d (bit 0);
    // GP27U 0x239238 / 0x239248 / 0x238fc4 / 0x238fdf. ld_setup_statistics calls set_bit0(1) then set_bit1(0) [C: decode].
    for (spec, bit1, bit0, g1, g0) in
        [(&KTC, 0x239eba, 0x239eca, 0x239a62, 0x239a7d), (&GP27U, 0x239238, 0x239248, 0x238fc4, 0x238fdf)]
    {
        let Some(img) = image(spec.fragment) else { return };
        let mut m = Machine::from_board(&img, embedded(spec.board).unwrap().without_pm_peer()).unwrap(); // hooks first: not a cached boot
        let calls: Rc<RefCell<Vec<(u32, u32)>>> = Rc::default();
        for (name, addr) in [(1u32, bit1), (0, bit0)] {
            let c = Rc::clone(&calls);
            m.add_call_hook(addr, move |r, _| {
                c.borrow_mut().push((name, r[3]));
                Ok(0)
            });
        }
        m.step(200_000_000).unwrap();
        assert_eq!(*calls.borrow(), [(0, 1), (1, 0)], "{}: set_bit0(1) then set_bit1(0)", spec.board);
        assert_eq!((call_keep(&mut m, g1, &[]), call_keep(&mut m, g0, &[])), (0, 1), "{}: 2E:3F reads 1", spec.board);
    }
}
