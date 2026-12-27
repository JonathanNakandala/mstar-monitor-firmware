//! Class determination: each rule once, plus the MMIO and SPR forms that must cap at B.

use super::{class_of, dell, kinds};
use crate::classify::Class;

#[test]
fn arithmetic_and_stack_traffic_is_pure() {
    let c = class_of(
        &dell(),
        "bn.addi r1,r1,-0x8\nbn.sw 0x4(r1),r9\nbn.addi r3,r3,0x1\nbn.lwz r9,0x4(r1)\nbn.addi r1,r1,0x8\nbt.jr r9",
    );
    assert_eq!((c.class, c.reasons.len(), c.complete), (Class::Pure, 0, true));
}

#[test]
fn absolute_data_outside_every_window_is_stock_state() {
    let c = class_of(&dell(), "bg.movhi r3,0x48\nbg.ori r3,r3,0x7000\nbn.lwz r4,0x0(r3)\nbt.jr r9");
    assert_eq!(c.class, Class::StockState);
    assert_eq!(kinds(&c), ["stock-data"]);
}

#[test]
fn a_direct_call_is_stock_state_and_is_recorded() {
    let c = class_of(&dell(), "bg.jal 0x2000\nbt.jr r9");
    assert_eq!((c.class, c.calls.clone()), (Class::StockState, vec![0x2000]));
}

#[test]
fn a_store_into_an_mmio_window_is_mmio() {
    let c = class_of(&dell(), "bg.movhi r3,0xa000\nbg.ori r3,r3,0x1000\nbn.sw 0x4(r3),r4\nbt.jr r9");
    assert_eq!(c.class, Class::Mmio);
    assert!(kinds(&c).contains(&"mmio-window"));
    assert!(c.reasons.iter().any(|r| r.detail.starts_with("spi-flash-controller")));
}

#[test]
fn forming_an_mmio_address_is_mmio_even_without_a_dereference() {
    let c = class_of(&dell(), "bg.movhi r3,0xa020\nbt.jr r9");
    assert_eq!(c.class, Class::Mmio);
    assert!(kinds(&c).contains(&"mmio-address-formed"));
}

#[test]
fn a_load_through_an_unknown_pointer_is_mmio() {
    let c = class_of(&dell(), "bn.lwz r4,0x0(r3)\nbt.jr r9");
    assert_eq!((c.class, kinds(&c)), (Class::Mmio, vec!["unbounded-pointer"]));
}

#[test]
fn a_join_point_forgets_constants() {
    // r3 is a constant in the first block, but the branch target makes it unknown afterwards.
    let c = class_of(&dell(), "bg.ori r3,r0,0x1234\nbn.bf 0x100a\nbn.addi r3,r3,0x1\nbn.lwz r4,0x0(r3)\nbt.jr r9");
    assert!(kinds(&c).contains(&"unbounded-pointer"));
    // Without the branch the same load is a known constant address.
    let straight = class_of(&dell(), "bg.ori r3,r0,0x1234\nbn.addi r3,r3,0x1\nbn.lwz r4,0x0(r3)\nbt.jr r9");
    assert_eq!(kinds(&straight), ["stock-data"]);
}

#[test]
fn a_relocated_immediate_is_not_a_number() {
    let ctx = dell();
    let mut items = crate::listing::parse(0x1000, "bg.movhi r3,0x0\nbn.lwz r4,0x0(r3)\nbt.jr r9");
    items[0].symbolic = true;
    let env = crate::classify::Env { windows: &ctx.windows, sprs: &ctx.sprs, link: ctx.link };
    let c = crate::classify::classify(&items, &env);
    assert_eq!(c.class, Class::Mmio);
}

#[test]
fn side_effect_sprs_are_mmio() {
    let ctx = dell();
    // SR (0x11) read is pure; SR write, interrupt mask (0x4800), tick count (0x5001) and an unlisted SPR are not.
    assert_eq!(class_of(&ctx, "bg.mfspr1 r3,0x11").class, Class::Pure);
    assert_eq!(class_of(&ctx, "bg.mfspr1 r3,0x2808").class, Class::Pure);
    for text in [
        "bg.mtspr1 r3,0x11",
        "bg.mfspr1 r3,0x4800",
        "bg.mtspr1 r3,0x4800",
        "bg.mfspr1 r3,0x5001",
        "bg.mfspr1 r3,0x7777",
    ] {
        let c = class_of(&ctx, text);
        assert_eq!((c.class, kinds(&c)), (Class::Mmio, vec!["spr-side-effect"]), "{text}");
    }
}

#[test]
fn an_spr_number_the_tracker_cannot_resolve_is_mmio() {
    let c = class_of(&dell(), "bg.mfspr r3,r4,0x0\nbt.jr r9");
    assert_eq!((c.class, kinds(&c)), (Class::Mmio, vec!["spr-unresolved"]));
    // r0 reads as zero: a constant number.
    assert_eq!(class_of(&dell(), "bg.mfspr r3,r0,0x2808").class, Class::Pure);
}

#[test]
fn interrupt_cache_and_sync_forms_are_mmio() {
    for text in ["bt.ei", "bt.di", "bt.rfe", "bt.sys", "bt.trap 0x1", "bg.flush_line r3", "bg.syncwritebuffer"] {
        let c = class_of(&dell(), text);
        assert_eq!(c.class, Class::Mmio, "{text}");
    }
}

#[test]
fn indirect_calls_and_jumps_are_mmio_but_returns_are_not() {
    assert_eq!(class_of(&dell(), "bt.jalr r5").class, Class::Mmio);
    assert_eq!(class_of(&dell(), "bt.jr r5").class, Class::Mmio);
    assert_eq!(class_of(&dell(), "bt.jr r9").class, Class::Pure);
}

#[test]
fn undecodable_bytes_leave_the_class_incomplete() {
    let c = class_of(&dell(), ".word 0xff");
    assert!(!c.complete);
}
