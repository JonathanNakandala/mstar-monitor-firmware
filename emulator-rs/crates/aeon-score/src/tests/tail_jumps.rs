//! Jumps and branches that leave the function body count as calls: class `stock_state`, callee class propagates.

use super::{class_of, dell, kinds};
use crate::Function;
use crate::classify::Class;
use crate::grade::Flag;
use crate::input::listing_function;
use crate::{Evidence, Run, score};

// class_of lays the text out from 0x1000; the bodies below are 0x1000..0x100c or so, so 0x2000 is outside.

#[test]
fn a_branch_inside_the_body_stays_pure() {
    let c = class_of(&dell(), "bn.bf 0x1008\nbn.addi r3,r3,0x1\nbn.addi r3,r3,0x1\nbt.jr r9");
    assert_eq!((c.class, c.reasons.len(), c.calls.len()), (Class::Pure, 0, 0));
    let c = class_of(&dell(), "bg.j 0x1000\nbt.jr r9");
    assert_eq!(c.class, Class::Pure, "a jump to the function's own first instruction is inside the body");
}

#[test]
fn an_unconditional_jump_out_of_the_body_is_a_call() {
    let c = class_of(&dell(), "bn.addi r3,r3,0x1\nbg.j 0x2000");
    assert_eq!((c.class, kinds(&c), c.calls.clone()), (Class::StockState, vec!["tail-jump"], vec![0x2000]));
}

#[test]
fn a_conditional_branch_out_of_the_body_is_a_call() {
    // The exit path is reachable, so the conditional form hands control to another function just the same.
    let c = class_of(&dell(), "bn.bf 0x2000\nbn.addi r3,r3,0x1\nbt.jr r9");
    assert_eq!((c.class, kinds(&c), c.calls.clone()), (Class::StockState, vec!["tail-jump"], vec![0x2000]));
}

#[test]
fn the_end_address_is_outside_the_body() {
    // 0x1000 + 4 + 2 = 0x1006 is the first byte after `bn.addi` + `bt.jr`.
    let c = class_of(&dell(), "bn.addi r3,r3,0x1\nbt.jr r9\nbg.j 0x1000");
    assert_eq!(c.class, Class::Pure);
    let end = 0x1000 + 4 + 2 + 4;
    let c = class_of(&dell(), &format!("bn.addi r3,r3,0x1\nbt.jr r9\nbg.j {end:#x}"));
    assert_eq!(c.class, Class::StockState);
}

#[test]
fn an_indirect_jump_is_mmio_as_before() {
    let c = class_of(&dell(), "bn.addi r3,r3,0x1\nbt.jr r5");
    assert_eq!((c.class, kinds(&c)), (Class::Mmio, vec!["indirect-jump"]));
}

#[test]
fn a_tail_jump_takes_the_class_of_a_scored_callee() {
    let ctx = dell();
    let ev = Evidence::default();
    let tail = listing_function("bn.addi r3,r3,0x1\nbg.j 0x2000", 0x1000, "tail");
    let callee = listing_function("bg.movhi r3,0xa020\nbt.jr r9", 0x2000, "callee");
    let funcs: Vec<Function> = vec![tail, callee];
    let (scored, doc) = score(&Run { ctx: &ctx, ev: &ev, flag: Flag::Off }, &funcs);
    assert_eq!((scored[0].class, scored[1].class), (Class::Mmio, Class::Mmio));
    assert_eq!(doc["functions"]["tail"]["class_reasons"][0]["kind"], "tail-jump");
}
