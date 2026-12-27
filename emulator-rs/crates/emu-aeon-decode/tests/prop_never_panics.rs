//! Property tests: decoding never panics, lengths are consistent, printing is total.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use emu_aeon_decode::{Insn, decode};
use emu_core::Addr;
use proptest::prelude::*;

proptest! {
    #![proptest_config(ProptestConfig::with_cases(256))]

    #[test]
    fn four_bytes_never_panic(bytes in proptest::array::uniform4(any::<u8>()), pc in any::<u32>()) {
        let (insn, len) = decode(Addr::new(pc), &bytes).unwrap();
        prop_assert_eq!(len, insn.len());
        prop_assert!((1..=4).contains(&len));
        let text = insn.to_string();
        prop_assert!(!text.is_empty());
        prop_assert_eq!(text.starts_with('.'), matches!(insn, Insn::Unknown { .. }));
    }

    #[test]
    fn any_prefix_never_panics(bytes in proptest::collection::vec(any::<u8>(), 0..8)) {
        let _ = decode(Addr::new(0x1000), &bytes);
    }

    #[test]
    fn extra_bytes_do_not_change_the_result(bytes in proptest::array::uniform4(any::<u8>()), extra in any::<u8>()) {
        let mut longer = bytes.to_vec();
        longer.push(extra);
        prop_assert_eq!(decode(Addr::new(0), &bytes).unwrap(), decode(Addr::new(0), &longer).unwrap());
    }
}
