//! PNG, deflate, GIF and HTML: round trips, files written by Pillow (synthetic gradients, in `tests/data`).
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::float_cmp,
    clippy::cast_precision_loss
)]

use fald_sim::deflate::{inflate, zlib_compress, zlib_decompress};
use fald_sim::html::{Slide, base64, page};
use fald_sim::{gif, png};

fn noise(n: usize, seed: u32) -> Vec<u8> {
    let mut s = seed;
    (0..n)
        .map(|_| {
            s = s.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
            (s >> 24) as u8
        })
        .collect()
}

#[test]
fn zlib_round_trips() {
    let mut cases: Vec<Vec<u8>> =
        vec![vec![], vec![7], vec![0; 100_000], noise(70_000, 3), b"abcabcabcabcabcabc".repeat(5000)];
    let mut mixed = noise(1000, 9);
    mixed.extend(vec![5; 3000]);
    mixed.extend(noise(1000, 10));
    cases.push(mixed);
    for data in cases {
        let z = zlib_compress(&data);
        assert_eq!(zlib_decompress(&z).unwrap(), data, "len {}", data.len());
    }
    assert!(zlib_compress(&vec![0; 100_000]).len() < 2000);
}

#[test]
fn inflate_stored_block() {
    let stored = [1, 3, 0, 0xFC, 0xFF, b'a', b'b', b'c'];
    assert_eq!(inflate(&stored).unwrap(), b"abc");
    assert!(inflate(&[1, 3]).is_err());
}

#[test]
fn png_round_trips_grey_and_rgb() {
    let grey = noise(37 * 21, 1);
    let bytes = png::encode(37, 21, 1, &grey).unwrap();
    let img = png::decode(&bytes).unwrap();
    assert_eq!((img.width, img.height, img.channels, &img.data), (37, 21, 1, &grey));
    let rgb: Vec<u8> = (0..64 * 40 * 3).map(|i| (i / 7) as u8).collect();
    let img = png::decode(&png::encode(64, 40, 3, &rgb).unwrap()).unwrap();
    assert_eq!((img.channels, &img.data), (3, &rgb));
    assert!(png::encode(3, 3, 1, &[0; 8]).is_none());
    assert!(png::encode(3, 3, 2, &[0; 18]).is_none());
}

#[test]
fn png_rejects_damage() {
    let mut bytes = png::encode(8, 8, 1, &[9; 64]).unwrap();
    assert!(png::decode(&bytes[..20]).is_err());
    let mid = bytes.len() / 2;
    bytes[mid] ^= 0xFF;
    assert!(png::decode(&bytes).is_err());
    assert!(png::decode(b"not a png").is_err());
}

#[test]
fn reads_pillow_pngs() {
    let g = png::decode(include_bytes!("data/pillow_grey.png")).unwrap();
    assert_eq!((g.width, g.height, g.channels), (64, 48, 1));
    assert_eq!(&g.data[..8], &[0, 4, 8, 12, 16, 20, 24, 28]);
    assert_eq!(&g.data[64..72], &[3, 6, 9, 12, 23, 18, 29, 31]);
    assert_eq!(g.data.iter().map(|&v| u64::from(v)).sum::<u64>(), 391_603);
    let c = png::decode(include_bytes!("data/pillow_rgb.png")).unwrap();
    assert_eq!((c.width, c.height, c.channels), (64, 48, 3));
    assert_eq!(&c.data[(64 + 5) * 3..(64 + 5) * 3 + 3], &[18, 237, 45]);
    assert_eq!(c.data.iter().map(|&v| u64::from(v)).sum::<u64>(), 1_138_176);
}

#[test]
fn crc_and_adler_known_values() {
    assert_eq!(png::crc32(b"123456789"), 0xCBF4_3926);
    assert_eq!(fald_sim::deflate::adler32(b"Wikipedia"), 0x11E6_0398);
}

#[test]
fn base64_known_values() {
    assert_eq!(base64(b""), "");
    assert_eq!(base64(b"f"), "Zg==");
    assert_eq!(base64(b"fo"), "Zm8=");
    assert_eq!(base64(b"foo"), "Zm9v");
    assert_eq!(base64(b"foobar"), "Zm9vYmFy");
}

#[test]
fn gif_has_the_right_shape() {
    let frames = vec![noise(30 * 20, 4), vec![200; 600]];
    let g = gif::encode(30, 20, &frames, 5).unwrap();
    assert_eq!(&g[..6], b"GIF89a");
    assert_eq!(g.last(), Some(&0x3B));
    assert!(gif::encode(30, 20, &[vec![0; 5]], 5).is_none());
    assert!(gif::encode(30, 20, &[], 5).is_none());
}

#[test]
fn html_is_offline() {
    let slide = Slide { main: vec![1, 2, 3], shadow: vec![4, 5], caption: "frame \"0\" <b>".into() };
    let html = page("Test <scene>", &[slide], 100);
    for bad in ["http:", "https:", "src=\"//", "<script src", "@import", "<link"] {
        assert!(!html.contains(bad), "{bad}");
    }
    assert!(html.contains("data:image/png;base64,"));
    assert!(!html.contains("<b>") && !html.contains("<scene>"));
}
