//! Property: `LatchRegion` behaves like a byte map with 0 for unwritten bytes.
#![allow(clippy::unwrap_used, clippy::panic)]

use emu_bus::{LatchRegion, Region};
use emu_core::Width;
use proptest::prelude::*;
use std::collections::HashMap;

fn width() -> impl Strategy<Value = Width> {
    prop_oneof![Just(Width::Byte), Just(Width::Half), Just(Width::Word)]
}

proptest! {
    #[test]
    fn latch_matches_a_byte_map(ops in prop::collection::vec((any::<bool>(), 0u32..0x40, width(), any::<u32>()), 1..200)) {
        let mut latch = LatchRegion::new(0x44);
        let mut model: HashMap<u32, u8> = HashMap::new();
        for (is_write, off, w, v) in ops {
            if is_write {
                latch.write(off, w, v).unwrap();
                for i in 0..w.bytes() as u32 {
                    model.insert(off + i, (v >> (8 * i)) as u8);
                }
            } else {
                let want = (0..w.bytes() as u32).fold(0u32, |a, i| a | u32::from(*model.get(&(off + i)).unwrap_or(&0)) << (8 * i));
                prop_assert_eq!(latch.read(off, w).unwrap(), want);
            }
        }
    }
}
