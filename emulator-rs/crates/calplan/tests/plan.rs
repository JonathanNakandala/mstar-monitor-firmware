//! Order, refusals, and that every cut-off of a plan leaves each unit old, switched off, or new.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use calplan::{
    CAL_RECORD, FACTORY_BASE, FACTORY_SIZE, LUT_ID, MATRIX_ID, MAX_WRITE, PAGE, Plan, Refused, Unit, cal_base,
    cal_unit, factory_units, hdr_records, plan_cal, plan_hdr, plan_hdr_restore,
};
use proptest::prelude::*;

/// Synthetic factory tables: every record with an id and a good check. No unit data.
fn tables(seed: u8, matrix: [i16; 9]) -> Vec<u8> {
    let mut out = vec![0u8; FACTORY_SIZE];
    for (n, u) in factory_units().iter().enumerate() {
        let record = &mut out[u.start..u.start + u.len];
        record[0] = if u.len == 21 { n as u8 - 4 } else { [LUT_ID, 0x11, 0x12, 0x13][n] };
        let end = record.len() - 2;
        for (i, b) in record[1..end].iter_mut().enumerate() {
            *b = (i as u8).wrapping_mul(7).wrapping_add(seed).wrapping_add(n as u8);
        }
        if record[0] == MATRIX_ID && u.len == 21 {
            for (w, v) in record[1..19].as_chunks_mut::<2>().0.iter_mut().zip(matrix) {
                *w = v.to_le_bytes();
            }
        }
        record[end] = record[1..end].iter().fold(0, |a, b| a ^ b);
        record[end + 1] = 0;
    }
    out
}

const UNIT: [i16; 9] = [1024, 0, 0, 0, 1024, 0, 0, 0, 1024];
const NEW: [i16; 9] = [784, 211, 29, 0, 1024, 0, 0, 0, 1024];

/// `target` for HDR: only HDR Normal's two records taken from another seed.
fn calibrated(current: &[u8]) -> Vec<u8> {
    let other = tables(99, NEW);
    let mut out = current.to_vec();
    for u in hdr_records(current).unwrap() {
        out[u.start..u.start + u.len].copy_from_slice(&other[u.start..u.start + u.len]);
    }
    out
}

fn apply(image: &mut [u8], base: u32, plan: &Plan, count: usize) {
    for w in &plan.writes[..count] {
        let at = (w.offset - base) as usize;
        image[at..at + w.data.len()].copy_from_slice(&w.data);
    }
}

/// Every prefix: each unit equals the old bytes, the new bytes, or is switched off.
fn never_mixed(base: u32, units: &[Unit], current: &[u8], target: &[u8], plan: &Plan) {
    for count in 0..=plan.writes.len() {
        let mut image = current.to_vec();
        apply(&mut image, base, plan, count);
        for u in units {
            let now = &image[u.start..u.start + u.len];
            assert!(
                now == &current[u.start..u.start + u.len]
                    || now == &target[u.start..u.start + u.len]
                    || image[u.switch] == u.off,
                "prefix {count}: unit at {} is mixed",
                u.start
            );
        }
    }
    let mut image = current.to_vec();
    apply(&mut image, base, plan, plan.writes.len());
    assert_eq!(image, target);
    for w in &plan.writes {
        assert!(w.data.len() <= MAX_WRITE && !w.data.is_empty());
        assert_eq!(w.offset / PAGE, (w.offset + w.data.len() as u32 - 1) / PAGE);
    }
}

#[test]
fn hdr_apply_and_restore_are_exact_and_never_mixed() {
    let current = tables(1, UNIT);
    let target = calibrated(&current);
    let plan = plan_hdr(&current, &target).unwrap();
    never_mixed(FACTORY_BASE, &factory_units(), &current, &target, &plan);
    let back = plan_hdr_restore(&target, &current).unwrap();
    never_mixed(FACTORY_BASE, &factory_units(), &target, &current, &back);
}

#[test]
fn hdr_restore_recovers_from_every_interruption() {
    let current = tables(1, UNIT);
    let target = calibrated(&current);
    let plan = plan_hdr(&current, &target).unwrap();
    for count in 0..=plan.writes.len() {
        let mut image = current.clone();
        apply(&mut image, FACTORY_BASE, &plan, count);
        let back = plan_hdr_restore(&image, &current).unwrap();
        apply(&mut image, FACTORY_BASE, &back, back.writes.len());
        assert_eq!(image, current, "after {count} writes");
    }
}

#[test]
fn hdr_refuses_what_it_does_not_understand() {
    let current = tables(1, UNIT);
    let target = calibrated(&current);
    assert!(matches!(plan_hdr(&current[1..], &target), Err(Refused::Length { .. })));
    let mut outside = target.clone();
    outside[970] ^= 1; // another table
    assert!(matches!(plan_hdr(&current, &outside), Err(Refused::Outside(_))));
    let mut bad = current.clone();
    bad[5] ^= 1; // check byte of table 0x17 no longer matches
    assert_eq!(plan_hdr(&bad, &target), Err(Refused::Record(LUT_ID)));
    let wild = calibrated(&current);
    let mut wild = wild;
    let m = hdr_records(&wild).unwrap()[0];
    wild[m.start + 2] ^= 0x04; // row 0 no longer sums to 1024
    let end = m.start + m.len - 2;
    wild[end] = wild[m.start + 1..end].iter().fold(0, |a, b| a ^ b);
    assert!(matches!(plan_hdr(&current, &wild), Err(Refused::Matrix(_))));
    assert!(plan_hdr(&current, &current).unwrap().writes.is_empty());
}

fn cal(flags: &[usize], fill: u8) -> Vec<u8> {
    let mut r = vec![fill; CAL_RECORD];
    r[..15].fill(0);
    for &f in flags {
        r[f] = 1;
    }
    r[14] = flags.len() as u8;
    r
}

#[test]
fn cal_count_byte_goes_off_first_and_on_last() {
    for slot in [1, 2] {
        let (old, new) = (cal(&[1, 2, 9], 3), cal(&[1, 2, 3, 9], 4));
        let base = cal_base(slot).unwrap();
        let plan = plan_cal(slot, &old, &new, false).unwrap();
        assert_eq!((plan.writes[0].offset, plan.writes[0].data.clone()), (base + 14, vec![0xFF]));
        assert_eq!(plan.writes.last().unwrap().data, vec![4]);
        never_mixed(base, &[cal_unit()], &old, &new, &plan);
    }
}

#[test]
fn cal_refuses_an_empty_target_unless_restoring() {
    let (old, empty) = (cal(&[1], 3), cal(&[], 3));
    assert_eq!(plan_cal(1, &old, &empty, false), Err(Refused::CalHeader));
    assert!(plan_cal(1, &old, &empty, true).is_ok());
    assert_eq!(plan_cal(3, &old, &old, false), Err(Refused::Slot(3)));
}

proptest! {
    #![proptest_config(ProptestConfig::with_cases(32))]
    #[test]
    fn any_change_is_exact(at in proptest::collection::vec((15usize..CAL_RECORD, any::<u8>()), 0..40)) {
        let old = cal(&[1, 9], 5);
        let mut new = old.clone();
        for (i, v) in at {
            new[i] = v;
        }
        let plan = plan_cal(2, &old, &new, false).unwrap();
        let mut image = old.clone();
        apply(&mut image, cal_base(2).unwrap(), &plan, plan.writes.len());
        prop_assert_eq!(image, new);
    }
}
