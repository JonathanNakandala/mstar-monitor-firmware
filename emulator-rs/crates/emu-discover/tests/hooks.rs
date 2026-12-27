//! Hook candidates from a synthetic program: a loop that calls one routine per iteration, and that routine doing the
//! poll / write / write / read shape of a bridge read.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::*;
use emu_discover::{candidates, compare_hooks};

const F: u32 = 0x200;

fn program() -> Vec<u8> {
    let mut main = load_reg();
    // L = 0x108: three filler instructions, call F three times (the pass loop needs three per-iteration calls), jump back.
    main.extend([ori(6, 6, 0); 6]);
    main.extend([jal(F as i32 - 0x120), jal(F as i32 - 0x124), jal(F as i32 - 0x128), j(0x108 - 0x12c)]);
    let mut img =
        image(&[(START, main), (F, vec![lbz(4, 3, 12), sb(3, 0, 5), sb(3, 4, 5), lbz(4, 3, 12), lbz(4, 3, 8)])]);
    let at = F as usize + 20;
    img[at..at + 2].copy_from_slice(&JR_R9.to_be_bytes());
    img
}

#[test]
fn a_routine_called_once_per_iteration_is_a_main_loop_candidate() {
    let r = go(&program(), 3000, 100_000);
    let c = candidates(&r.flow);
    let m: Vec<_> = c.iter().filter(|c| c.hook == "main_loop").collect();
    let f = m.iter().find(|c| c.address == F).unwrap_or_else(|| panic!("{c:?}"));
    assert!(f.evidence.contains("once per iteration"), "{}", f.evidence);
    assert!(
        m.iter().any(|c| c.address == 0x108 && c.evidence.contains("head of the loop")),
        "the loop head is a candidate too"
    );
    assert_eq!(
        compare_hooks(&c, &[("main_loop", F), ("standby", 0x1234)]),
        vec![("main_loop", F, true), ("standby", 0x1234, false)]
    );
}

#[test]
fn a_poll_write_write_read_routine_is_a_pm_read_candidate() {
    let r = go(&program(), 3000, 100_000);
    let c = candidates(&r.flow);
    let p: Vec<_> = c.iter().filter(|c| c.hook == "pm_read").collect();
    assert_eq!(p.len(), 1, "{c:?}");
    assert_eq!(p[0].address, F);
    assert!(p[0].evidence.contains("0xa0f00100") && p[0].evidence.contains("0xa0f00104"), "{}", p[0].evidence);
}

#[test]
fn a_routine_that_never_returns_is_a_standby_candidate() {
    // main: call G; G: loop forever.
    let mut main = load_reg();
    main.extend([jal(0x200 - 0x108)]);
    let img = image(&[(START, main), (0x200, vec![ori(6, 6, 0), ori(6, 6, 0), j(-8)])]);
    let r = go(&img, 500, 100_000);
    let c = candidates(&r.flow);
    assert!(c.iter().any(|c| c.hook == "standby" && c.address == 0x200), "{c:?}");
}
