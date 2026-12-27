//! Streaming equals one-shot on random splits, and two algebraic properties.
#![allow(missing_docs, clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use mstar_checksums::{Crc16Partition, Crc32Boot, Sum16, crc16_partition, crc16_partition_update, crc32_boot, sum16};
use proptest::prelude::*;

proptest! {
    #[test]
    fn split_update_equals_one_shot(data in proptest::collection::vec(any::<u8>(), 0..2048), cuts in proptest::collection::vec(any::<usize>(), 0..6)) {
        let mut points: Vec<usize> = cuts.iter().map(|c| c % (data.len() + 1)).collect();
        points.sort_unstable();
        let (mut a, mut b, mut c) = (Crc32Boot::new(), Crc16Partition::new(), Sum16::new());
        let mut prev = 0;
        for p in points.into_iter().chain(std::iter::once(data.len())) {
            let part = &data[prev..p];
            a.update(part);
            b.update(part);
            c.update(part);
            prev = p;
        }
        prop_assert_eq!(a.finalize(), crc32_boot(&data));
        prop_assert_eq!(b.finalize(), crc16_partition(&data));
        prop_assert_eq!(c.finalize(), sum16(&data));
    }

    #[test]
    fn message_plus_crc16_gives_zero(data in proptest::collection::vec(any::<u8>(), 0..1024)) {
        let crc = crc16_partition(&data);
        prop_assert_eq!(crc16_partition_update(crc, &crc.to_be_bytes()), 0);
    }

    #[test]
    fn crc32_is_affine_over_gf2(a in proptest::collection::vec(any::<u8>(), 64), b in proptest::collection::vec(any::<u8>(), 64)) {
        let x: Vec<u8> = a.iter().zip(&b).map(|(p, q)| p ^ q).collect();
        let zero = [0u8; 64];
        prop_assert_eq!(crc32_boot(&x) ^ crc32_boot(&zero), (crc32_boot(&a) ^ crc32_boot(&zero)) ^ (crc32_boot(&b) ^ crc32_boot(&zero)));
    }
}
