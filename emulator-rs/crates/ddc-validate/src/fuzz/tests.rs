use super::*;
use crate::frame::{Dir, check};
use crate::msg::check_request;
use crate::vendor::Family;

#[test]
fn deterministic() {
    assert_eq!(payload_corpus(7, 50), payload_corpus(7, 50));
    assert_ne!(payload_corpus(7, 50), payload_corpus(8, 50));
    assert!(payload_corpus(1, 0).len() > 1500);
    assert!(payload_corpus(1, 0).iter().all(|p| !p.is_empty() && p.len() <= 0x7F));
}

#[test]
fn any_single_byte_change_is_caught() {
    for seed in [build_request(&[1, 0x10]), build_request(&[3, 0x10, 0, 50])] {
        for i in 0..seed.len() {
            for bit in 0..8 {
                let mut f = seed.clone();
                if let Some(b) = f.get_mut(i) {
                    *b ^= 1 << bit;
                }
                let (_, fs) = check_request(&f, Family::Standard);
                assert!(!fs.is_empty(), "byte {i} bit {bit} not detected");
            }
        }
    }
}

#[test]
fn mutated_frames_never_panic_and_are_flagged() {
    for f in frame_corpus(42, 2000) {
        let (_, fs) = check(Dir::Request, &f);
        let (_, vs) = check_request(&f, Family::Dell);
        assert!(vs.len() >= fs.len());
        if f.len() < 5 {
            assert!(!fs.is_empty(), "{f:02X?}");
        }
    }
}
