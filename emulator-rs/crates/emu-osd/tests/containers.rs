//! The per-board container allow-list: the renderer opens the board's fonts and its own two containers and nothing
//! else. Synthetic: no image is needed to see a refusal, and an allowed id fails later, on the missing table.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_osd::res::{Containers, OSD_PARTITIONS, Resources, allowed_containers, partition, partition_in};

#[test]
fn only_the_listed_ids_are_opened() {
    // the default list is the Dell's: the UP3218K ids and the two released-by-fingerprint ids are refused
    for id in [0x0811, 0x0821, 0x0817, 0x0827, 0x0109, 0x010f] {
        assert!(partition(&[], id).unwrap_err().contains("refused"), "{id:04x}");
    }
    // an explicit list opens what it names (the empty image has no table: that is the next error)
    assert!(partition_in(&[], 0x0811, &[0x0811]).unwrap_err().contains("partition table"));
    assert!(partition_in(&[], 0x0811, &[0x0821]).unwrap_err().contains("refused"));
    assert!(OSD_PARTITIONS.contains(&0x0810) && !OSD_PARTITIONS.contains(&0x0811));
}

#[test]
fn the_boards_and_their_pairs() {
    assert_eq!(allowed_containers("dell-up2718q"), [Containers::DELL]);
    assert_eq!(allowed_containers("dell-up3218k"), [Containers::UP3218K]);
    assert_eq!(allowed_containers("dell-up3218k-m2t102"), [Containers::UP3218K]);
    assert_eq!(allowed_containers("samsung-odyssey-g5"), [Containers::SAMSUNG]);
    for board in ["ktc-m27p20p", "cooler-master-gp27u", "lg-28mq780", "hp"] {
        assert!(allowed_containers(board).is_empty(), "{board}: KTC and the rest are not on the list");
    }
    // a pair outside the list never reaches a partition
    let e = Resources::from_flash_for(&[], Containers { bitmaps: 0x0817, strings: 0x0827 }).err().unwrap();
    assert!(e.contains("refused"), "{e}");
    let e = Resources::from_flash_for(&[], Containers { bitmaps: 0x0109, strings: 0x0821 }).err().unwrap();
    assert!(e.contains("refused"), "{e}");
    assert!(Resources::from_flash_for(&[], Containers::UP3218K).err().unwrap().contains("partition table"));
}
