//! Runs on the Dell dump (`firmware-library`, not in a fresh checkout, hence ignored).

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use boot_logo::Error;
use boot_logo::container::Container;
use boot_logo::partition::{changed_sectors, read, replace};
use boot_logo::picture::{decode, replace_frames, test_card};
use boot_logo::show::{Buffer, PASSES, main_loop, passes};

const LIMIT: u64 = 600_000_000;

fn dump() -> Vec<u8> {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../../../firmware-library/UP2718Q-full-1.bin");
    emu_core::dump::read(path).unwrap()
}

#[test]
#[ignore = "needs the Dell dump"]
fn stock_partition_round_trips_byte_for_byte() {
    let flash = dump();
    let logo = read(&flash).unwrap();
    let stock = Container::parse(&logo.content).unwrap();
    assert_eq!(stock.bitmaps.len(), 24);
    assert_eq!(stock.serialise(), logo.content);
    // The stock compressor reproduces the stock stream, so the rebuilt image is the dump itself.
    let (built, length) = replace(&flash, &logo.content).unwrap();
    assert_eq!((length, built == flash), (logo.stream_len, true));
}

#[test]
#[ignore = "needs the Dell dump"]
fn a_replaced_picture_is_shown_at_boot() {
    let flash = dump();
    let stock = Container::parse(&read(&flash).unwrap().content).unwrap();
    let frames = replace_frames(&stock, &[test_card(443)], 0).unwrap();
    let (built, _) = replace(&flash, &frames.serialise()).unwrap();
    // Outside partition 0880 nothing differs; inside the trailer sector only its CRC-16.
    let entry = read(&flash).unwrap().entry;
    let end = (entry.address + entry.length) as usize;
    let sectors = changed_sectors(&flash, &built);
    assert!(sectors.iter().all(|&s| s + 4096 > entry.address as usize && s < end));
    let last: Vec<usize> = (0x2c_2000..0x2c_3000).filter(|&i| flash[i] != built[i]).collect();
    assert_eq!(last, [end - 2, end - 1]);

    let shots = passes(&built, LIMIT).unwrap();
    assert_eq!(shots.len(), PASSES);
    let shown = shots.last().unwrap().centre(443);
    let wanted = decode(&frames.bitmaps[23]).rgba;
    // The panel path keeps 5 or 6 bits a channel, so allow one step of that.
    let worst = shown.iter().zip(&wanted).map(|(a, b)| a.abs_diff(*b)).max().unwrap();
    assert!(worst <= 8, "the last pass shows the last replaced frame: worst channel difference {worst}");
}

#[test]
#[ignore = "needs the Dell dump"]
fn a_picture_that_cannot_fit_is_refused() {
    let flash = dump();
    let mut content = read(&flash).unwrap().content;
    // A linear congruential stream: it does not compress.
    let mut x = 1u32;
    for b in content.iter_mut().skip(0xba) {
        x = x.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        *b = (x >> 24) as u8;
    }
    assert!(matches!(replace(&flash, &content), Err(Error::TooLarge { .. })));
}

/// A flash write cut short leaves erased sectors inside the stream. Inflating fails, the loader skips the copy, and
/// the registration routine still reads the header buffer: whether the boot finishes depends on what DRAM held.
#[test]
#[ignore = "needs the Dell dump"]
fn an_erased_sector_hangs_the_boot_unless_the_buffer_happens_to_be_zero() {
    let flash = dump();
    let at = read(&flash).unwrap().entry.address as usize;
    let good = main_loop(&flash, Buffer::Filled, LIMIT).unwrap();
    assert_eq!(good.inflate_errors, 0);
    let cases: [(&str, std::ops::Range<usize>); 3] = [
        ("first sector erased", at..0x1a_9000),
        ("a middle sector erased", 0x1c_0000..0x1c_1000),
        ("all but the trailer sector erased", at..0x2c_2000),
    ];
    for (name, range) in cases {
        let mut damaged = flash.clone();
        damaged[range].fill(0xff);
        let filled = main_loop(&damaged, Buffer::Filled, LIMIT);
        let zeroed = main_loop(&damaged, Buffer::Zeroed, LIMIT);
        println!("{name}: filled {filled:?}; zeroed {zeroed:?}");
        assert!(filled.is_err(), "{name}");
        assert_eq!(zeroed.unwrap().inflate_errors, 1, "{name}");
    }
}
