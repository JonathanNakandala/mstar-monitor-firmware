//! Edge cases; equality with the Python reference is tested from Python (`test_pmcore.py`).

use crate::detect::{Thresholds, windows, xrefs};
use crate::flow::{Opcodes, reachable};
use crate::mirror::{released, runs, scan};

const ANY: Thresholds = Thresholds { w: 4, ones_lo: 0.0, ones_hi: 1.0, close_max: 1.0, dmin: 1 };

#[test]
fn every_window_of_a_short_buffer() {
    assert_eq!(windows(&[1, 2, 3, 4, 5], ANY), vec![0, 1]);
    assert_eq!(windows(&[1, 2, 3, 4], ANY), vec![0]);
    assert!(windows(&[1, 2, 3], ANY).is_empty());
    assert!(windows(&[], ANY).is_empty());
}

#[test]
fn distinct_count_follows_the_window() {
    let t = Thresholds { dmin: 4, ..ANY };
    assert_eq!(windows(&[1, 1, 2, 3, 4, 4], t), vec![1]);
}

#[test]
fn xrefs_need_six_bytes() {
    assert_eq!(xrefs(&[0x90, 0x12, 0x34, 0, 0, 0]), vec![(0, 0x1234)]);
    assert!(xrefs(&[0x90, 0x12, 0x34, 0, 0]).is_empty());
}

#[test]
fn flow_stops_at_a_return_and_at_a_block() {
    let (mut lengths, cond) = ([1u8; 256], [0u8; 256]);
    lengths[0x02] = 3;
    let ops = Opcodes { lengths: &lengths, cond: &cond };
    let code = [0x00, 0x22, 0x00, 0x02, 0x00, 0x00];
    let (mark, starts) = reachable(&code, &[0], &[0; 6], 6, 100, ops);
    assert_eq!((mark, starts), (vec![1, 1, 0, 0, 0, 0], vec![0, 1]));
    let (mark, _) = reachable(&code, &[0], &[0, 1], 6, 100, ops);
    assert_eq!(mark, vec![1, 0, 0, 0, 0, 0]);
    let (_, starts) = reachable(&code, &[3], &[], 6, 100, ops);
    assert_eq!(starts, vec![3, 0, 1]);
}

#[test]
fn mirror_positions() {
    let c = scan(&[1, 2, 3, 4], &[1, 2, 9, 4], &[0; 4], 4, 2, 0.5);
    assert_eq!((c.end, c.compared, c.differing), (4, 4, vec![2]));
    assert_eq!(c.agree, vec![(0, 4)]);
    assert_eq!(runs(&[1, 1, 0, 1], 0, 4, 1), vec![(0, 2), (3, 4)]);
    assert_eq!(released(&[1, 0], &[1, 0], &[0, 0], &[1, 1], &[5, 5], &[5, 5], 2), vec![0, 1]);
}
