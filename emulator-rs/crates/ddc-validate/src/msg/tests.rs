use super::*;
use crate::frame::{build_reply, build_request};

fn rules(f: &[Finding]) -> Vec<&'static str> {
    f.iter().map(|x| x.rule).collect()
}

#[test]
fn clean_get_vcp_pair() {
    let (rq, f) = check_request(&build_request(&[1, 0x10]), Family::Standard);
    assert!(f.is_empty());
    let (rp, f) = check_reply(&build_reply(&[2, 0, 0x10, 0, 0, 100, 0, 75]), Some(&rq));
    assert!(f.is_empty(), "{f:?}");
    assert!(check_pair(&rq, Some(&rp)).is_empty());
}

#[test]
fn request_rules() {
    assert_eq!(rules(&check_request(&build_request(&[1]), Family::Standard).1), ["opcode-length"]);
    assert_eq!(rules(&check_request(&build_request(&[3, 0xAC, 0, 1]), Family::Standard).1), ["vcp-access"]);
    assert_eq!(rules(&check_request(&build_request(&[1, 0]), Family::Standard).1), ["vcp-range"]);
    assert_eq!(rules(&check_request(&build_request(&[]), Family::Standard).1), ["empty-request"]);
    assert!(rules(&check_request(&build_request(&[0xF3, 0, 0]), Family::Standard).1).is_empty());
}

#[test]
fn f1_is_vendor_on_dell_not_a_length_error() {
    let f = check_request(&build_request(&[0xF1, 0x31, 1, 2, 3]), Family::Dell).1;
    assert_eq!(rules(&f), ["vendor"]);
    assert_eq!(rules(&check_request(&build_request(&[0xF1, 0x31, 1]), Family::Standard).1), ["opcode-length"]);
}

#[test]
fn reply_rules() {
    let bad = |d: &[u8]| rules(&check_reply(&build_reply(d), None).1);
    assert_eq!(bad(&[2, 2, 0x10, 0, 0, 100, 0, 5]), ["vcp-result"]);
    assert_eq!(bad(&[2, 0, 0x10, 0, 0, 100, 0, 101]), ["vcp-over-max"]);
    assert_eq!(bad(&[2, 0, 0x10, 0, 0, 0, 0, 5]), ["vcp-over-max", "vcp-zero-max"]);
    assert_eq!(bad(&[2, 1, 0x10, 0, 0, 100, 0, 0]), ["vcp-unsupported-values"]);
    assert_eq!(bad(&[2, 0]), ["opcode-length"]);
    assert_eq!(bad(&[0xE3]), ["opcode-length"]);
    assert_eq!(bad(&[0x99, 1]), ["vendor"]);
}

#[test]
fn pair_rules() {
    let (rq, _) = check_request(&build_request(&[1, 0x10]), Family::Standard);
    let (wrong, _) = check_reply(&build_reply(&[2, 0, 0x12, 0, 0, 100, 0, 5]), Some(&rq));
    assert_eq!(rules(&check_pair(&rq, Some(&wrong))), Vec::<&str>::new());
    let (_, f) = check_reply(&build_reply(&[2, 0, 0x12, 0, 0, 100, 0, 5]), Some(&rq));
    assert_eq!(rules(&f), ["pair-code"]);
    assert_eq!(rules(&check_pair(&rq, None)), ["missing-reply"]);
    let (null, _) = check_reply(&build_reply(&[]), None);
    assert_eq!(rules(&check_pair(&rq, Some(&null))), ["null-reply"]);
    let (set, _) = check_request(&build_request(&[3, 0x10, 0, 5]), Family::Standard);
    assert_eq!(rules(&check_pair(&set, Some(&wrong))), ["unexpected-reply"]);
    assert!(check_pair(&set, None).is_empty());
}

#[test]
fn caps_pair_echoes_offset() {
    let (rq, _) = check_request(&build_request(&[0xF3, 0, 0x20]), Family::Standard);
    let (rp, _) = check_reply(&build_reply(&[0xE3, 0, 0x00, b'(']), None);
    assert_eq!(rules(&check_pair(&rq, Some(&rp))), ["pair-offset"]);
}
