//! One synthetic program per class (hand-assembled, no vendor bytes): what the run records and what is proposed.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::*;
use emu_aeon_exec::spr::SR;
use emu_bus::StrictTable;
use emu_discover::{Class, Config, End, Model, propose, run};
use emu_machine::{Machine, TICK_HANDLER};

/// The program: load the register address into r3, then `body` from 0x108.
fn program(body: &[u32]) -> Vec<u8> {
    let mut words = load_reg();
    words.extend_from_slice(body);
    image(&[(START, words)])
}

const L: i32 = 0x108;
const PARK: i32 = 0;

#[test]
fn poll_wait_for_a_bit_to_be_set() {
    // L: v = *REG & 0x80; if v == 0 goto L; park
    let img = program(&[lbz(4, 3, 0), andi(4, 4, 0x80), sfeqi(4, 0), bf(L - 0x114), j(PARK)]);
    let r = go(&img, 5000, 50);
    assert_eq!(r.end, End::PollBlocked { address: REG, pc: 0x108 });
    let u = &r.reads[0];
    assert_eq!((u.class, u.address, u.width, u.pc, u.exact), (Class::PollWait, REG, 1, 0x108, true));
    let p = propose(u, "stage1");
    assert_eq!((p.model, p.grade, p.needs_review), (Model::Fixed(0x80), 'I', false));
    assert!(p.evidence.contains("(v & 0x80) eq 0x0"), "{}", p.evidence);
}

#[test]
fn poll_wait_through_a_forward_exit_and_a_jump_back() {
    // L: v = *REG & 0x01; if v != 0 goto out; j L; out: park   (polarity: wait for the bit to be SET)
    let img = program(&[lbz(4, 3, 0), andi(4, 4, 1), sfnei(4, 0), bf(8), j(L - 0x118), j(PARK)]);
    let r = go(&img, 5000, 50);
    assert_eq!(r.reads[0].class, Class::PollWait);
    assert_eq!(propose(&r.reads[0], "stage1").model, Model::Fixed(1));
}

#[test]
fn poll_wait_for_a_bit_to_clear_after_a_write_is_a_self_clear_start_bit() {
    // *REG = 0x80 (start); L: if *REG & 0x80 goto L; park
    let img = program(&[
        ori(5, 0, 0x80),
        sb(3, 0, 5),
        lbz(4, 3, 0),
        andi(4, 4, 0x80),
        sfnei(4, 0),
        bf(0x110 - 0x11c),
        j(PARK),
    ]);
    let r = go(&img, 5000, 50);
    let u = &r.reads[0];
    assert!(u.written && u.class == Class::PollWait, "{u:?}");
    let p = propose(u, "stage1");
    assert_eq!((p.model, p.access), (Model::SelfClear(0x80), "rw"));
}

#[test]
fn a_poll_at_a_later_site_of_an_address_read_earlier_is_the_poll() {
    // One plain read of REG first, then a poll loop on the same register at another pc.
    let img =
        program(&[lbz(4, 3, 0), ori(4, 0, 1), lbz(4, 3, 0), andi(4, 4, 0x80), sfeqi(4, 0), bf(0x110 - 0x11c), j(PARK)]);
    let r = go(&img, 5000, 50);
    assert_eq!(r.end, End::PollBlocked { address: REG, pc: 0x110 });
    let u = &r.reads[0];
    assert_eq!((u.class, u.pc, u.exact, u.other_pcs.clone()), (Class::PollWait, 0x110, true, vec![0x108]));
    assert_eq!(propose(u, "stage1").model, Model::Fixed(0x80));
}

#[test]
fn a_poll_through_a_getter_routine_is_followed_into_the_caller() {
    // main: L: r3 = get(); if (r3 & 0x80) == 0 goto L. get: r3 = *r5 (a byte read followed by a return).
    let main = vec![
        movhi(5, REG >> 16),
        ori(5, 5, REG & 0xffff),
        jal(0x200 - 0x108),
        andi(4, 3, 0x80),
        sfeqi(4, 0),
        bf(0x108 - 0x114),
        j(PARK),
    ];
    let mut img = image(&[(START, main), (0x200, vec![lbz(3, 5, 0)])]);
    img[0x204..0x206].copy_from_slice(&JR_R9.to_be_bytes());
    let r = go(&img, 5000, 50);
    let u = &r.reads[0];
    assert_eq!((u.class, u.pc, u.caller), (Class::PollWait, 0x200, Some(0x10c)), "{u:?}");
    assert_eq!(propose(u, "stage1").model, Model::Fixed(0x80));
    assert!(u.context.iter().any(|l| l.contains("returns to 0x10c")), "{:?}", u.context);
}

#[test]
fn identity_compare_proposes_the_firmware_constant() {
    // if *REG != 0x5a goto fail; ok: park; fail: park
    let img = program(&[lbz(4, 3, 0), sfnei(4, 0x5a), bf(8), j(PARK), j(PARK)]);
    let r = go(&img, 200, 50);
    assert!(ended_by_budget(&r));
    let u = &r.reads[0];
    assert_eq!(u.class, Class::IdentityCompare);
    let p = propose(u, "stage1");
    assert_eq!((p.model, p.grade, p.needs_review), (Model::Fixed(0x5a), 'I', true));
    assert!(u.context.iter().any(|l| l.contains("bg.sfnei")), "{:?}", u.context);
}

#[test]
fn masked_test_outside_a_loop_is_a_status_test_with_the_default() {
    let img = program(&[lbz(4, 3, 0), andi(4, 4, 4), sfnei(4, 0), bf(8), j(PARK), j(PARK)]);
    let r = go(&img, 200, 50);
    let u = &r.reads[0];
    assert_eq!(u.class, Class::StatusTest);
    let p = propose(u, "stage1");
    assert_eq!((p.model, p.grade, p.needs_review), (Model::Latch, 'U', true));
}

#[test]
fn a_stored_value_is_a_data_read() {
    let img = program(&[lbz(4, 3, 0), sb(3, 8, 4), j(PARK)]);
    let r = go(&img, 200, 50);
    assert_eq!(r.reads[0].class, Class::Data);
    assert_eq!(propose(&r.reads[0], "stage1").model, Model::Latch);
}

#[test]
fn a_value_nobody_uses_is_unknown() {
    let img = program(&[lbz(4, 3, 0), ori(4, 0, 1), j(PARK)]);
    let r = go(&img, 200, 50);
    assert_eq!(r.reads[0].class, Class::Unknown);
}

#[test]
fn a_read_in_the_tick_handler_is_an_isr_status_read() {
    let mut img = program(&[j(PARK)]);
    let h = TICK_HANDLER as usize;
    img[h..h + 4].copy_from_slice(&lbz(4, 3, 0).to_be_bytes());
    img[h + 4..h + 6].copy_from_slice(&JR_R9.to_be_bytes());
    let table = StrictTable::load("").unwrap();
    let mut m = Machine::with_table(&img, table.clone(), true).unwrap();
    m.cpu.sprs.set(SR, 3);
    let r = run(&mut m, &table, Config { steps: 5000, poll_stop: 50 });
    let u = r.reads.first().expect("the handler ran");
    assert!(u.in_isr && u.class == Class::IsrStatus, "{u:?}");
    assert!(propose(u, "app").needs_review);
}

#[test]
fn known_rows_are_not_unknown_and_writes_are_listed() {
    let img = program(&[ori(5, 0, 1), sb(3, 4, 5), lbz(4, 3, 0), j(PARK)]);
    let table = StrictTable::load(&format!(
        "{{\n  \"{REG:#010x}\": {{\"access\":\"r\",\"phase\":\"app\",\"assumed_zero\":true}}\n}}\n"
    ))
    .unwrap();
    let mut m = Machine::with_table(&img, table.clone(), true).unwrap();
    let r = run(&mut m, &table, Config { steps: 100, poll_stop: 50 });
    assert!(r.reads.is_empty(), "{:?}", r.reads);
    assert_eq!(r.writes.len(), 1);
    assert_eq!(r.writes[0].address, REG + 4);
}

#[test]
fn a_sign_extended_half_word_tests_its_top_bit() {
    use emu_aeon_decode::Cond;
    let t = emu_discover::Test { mask: 0xffff, shift: 0, sext: 16, cond: Cond::Gts, imm: -1 };
    assert!(emu_discover::holds(&t, 0x7fff) && emu_discover::holds(&t, 0));
    assert!(!emu_discover::holds(&t, 0x8000) && !emu_discover::holds(&t, 0xffff));
}
