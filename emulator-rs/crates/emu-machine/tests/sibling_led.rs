//! The KTC M27P20 and Cooler Master GP27U local-dimming LED frames in the emulator.
//!
//! The firmware's own `ld_tick` is called with the tick flag set (what the timer interrupt does on hardware, as in
//! `mspi_led.rs` for the Dell). The LDM-DMA (`Trigger::LengthWrite`) and the MSPI chip select are attached;
//! the statistics the hardware would write to DRAM are written by the harness, and the frame on the modelled wire is
//! checked. Tags: [C] seen in a run of these tests or in decoded code, [I] inferred, [A] assumption, [U] unknown.
//! Images come from the git-ignored firmware library; every test skips with a message when one is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::unreadable_literal)]

mod sibling_led_rig;
use sibling_led_rig::*;

#[test]
fn ktc_frames_have_the_packet_format_and_the_wire_is_clean() {
    let Some(mut rig) = Rig::new(&KTC) else { return };
    assert!(rig.run(&level(0), 24) >= 10);
    let w = rig.wire.borrow();
    // The frame in flight at the first update was sent before the packet buffer was ever written: all fill bytes.
    assert!(w.frames[0].bytes.iter().all(|b| *b == 0x5A), "frame 0 is the untouched buffer fill [C]");
    for f in &w.frames[1..] {
        check_frame(&KTC, f);
    }
    assert!(w.frames[1..w.frames.len() - 1].iter().all(|f| f.released));
    assert_eq!(w.ignored_triggers, 0);
}

#[test]
fn ktc_black_and_white_scenes_give_the_floor_and_full_scale() {
    let Some(mut rig) = Rig::new(&KTC) else { return };
    rig.run(&level(0), 30);
    assert!(zone_bytes(&rig.last()).iter().all(|b| *b == 0x01), "black: every zone at the floor 1 [C]");
    rig.run(&level(255), 40);
    assert!(zone_bytes(&rig.last()).iter().all(|b| *b == 0xFF), "white: every zone at 255 [C]");
}

#[test]
fn ktc_zone_k_is_byte_4_plus_k_and_a_lit_zone_has_a_ring() {
    let Some(mut rig) = Rig::new(&KTC) else { return };
    for (x, y) in [(1usize, 0usize), (0, 1), (5, 3), (31, 0), (16, 9), (20, 4), (0, 17)] {
        rig.run(&level(0), 30);
        rig.run(&spot(x, y), 30);
        let f = rig.last();
        let at = 4 + y * 32 + x;
        assert_eq!(f.bytes[at], 255, "zone ({x},{y}) is byte {at}");
        let lit: Vec<usize> = (5..580).filter(|i| f.bytes[*i] > 1).collect();
        assert!(lit.len() > 1 && lit.contains(&at), "{lit:?}");
        // The ring: the four horizontal and vertical neighbours carry 0x59 (ring weight 89) [C], further ones less.
        if (1..31).contains(&x) && (1..17).contains(&y) {
            assert_eq!([f.bytes[at - 1], f.bytes[at + 1], f.bytes[at - 32], f.bytes[at + 32]], [0x59; 4]);
        }
    }
}

#[test]
fn ktc_steps_pass_through_unsmoothed_after_a_two_update_pipeline_delay() {
    // Pins what the rig shows: the configured rise 64 / fall 246 (config bytes 0x19001c/d) do NOT shape the output here;
    // a black to white step is complete in the third frame after the scene changes and white to black the same [C].
    // Why (`sibling_unknowns.rs`): the blend weight is 0 when the frame average jumps by 0x3600/65536 or more, so a
    // full-scale step is not smoothed; steps under 0x1400/65536 are [C].
    let Some(mut rig) = Rig::new(&KTC) else { return };
    rig.run(&level(0), 30);
    let mut up = vec![];
    for _ in 0..8 {
        rig.run(&level(255), 1);
        up.push(zone_bytes(&rig.last())[100]);
    }
    let mut down = vec![];
    for _ in 0..8 {
        rig.run(&level(0), 1);
        down.push(zone_bytes(&rig.last())[100]);
    }
    eprintln!("up {up:02x?} down {down:02x?}");
    assert!(up.iter().all(|v| *v == 0x01 || *v == 0xFF), "no intermediate level on the way up: {up:02x?}");
    assert!(down.iter().all(|v| *v == 0x01 || *v == 0xFF), "no intermediate level on the way down: {down:02x?}");
    assert_eq!((up[0], up[7], down[7]), (0x01, 0xFF, 0x01));
}

#[test]
fn gp27u_stock_boot_computes_no_frame_because_the_mode_byte_is_one() {
    let Some(mut rig) = Rig::new(&GP27U) else { return };
    assert_eq!(rig.m.read_memory(0x449e1e, 1).unwrap(), [1], "set to 1 by 0x23cc5c(1, 0) at instruction 88.35 M [C]");
    rig.run(&level(255), 40);
    assert_eq!(rig.wire.borrow().frames.len(), 0, "no frame goes out while the byte is 1 [C]");
}

#[test]
fn gp27u_frames_after_the_ddc_release_of_the_lock_have_the_ktc_format() {
    let Some(mut rig) = Rig::released(&GP27U) else { return };
    assert!(rig.run(&level(0), 24) >= 10);
    for f in &rig.wire.borrow().frames[1..] {
        check_frame(&GP27U, f);
    }
    // The GP27U floor is 0, not the KTC's 1, and a mid grey (128) already gives 255: another output curve or level
    // setting than the KTC [C]: both boots use mode 3 of a per-mode table in the image, and the two images ship different
    // mode 3 tables (`sibling_unknowns.rs`).
    assert!(zone_bytes(&rig.last()).iter().all(|b| *b == 0x00), "black: floor 0");
    rig.run(&level(255), 40);
    assert!(zone_bytes(&rig.last()).iter().all(|b| *b == 0xFF));
    rig.run(&level(128), 40);
    assert!(zone_bytes(&rig.last()).iter().all(|b| *b == 0xFF), "grey 128 already at 255");
}
