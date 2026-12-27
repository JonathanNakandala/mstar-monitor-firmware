//! The decoder against synthetic EDIDs: the `emu-source` builder (a second implementation of the format) and blocks
//! made by hand from the standards. No monitor data.

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use edid_modes::edid::{decode, find_all};
use edid_modes::mode::{compact, distinct, name};

fn names(bytes: &[u8]) -> Vec<String> {
    distinct(&decode(bytes, 0).unwrap().modes()).iter().map(|m| name(m.0)).collect()
}

fn blank() -> [u8; 128] {
    let mut b = [0u8; 128];
    b[..8].copy_from_slice(&edid_modes::base::MAGIC);
    b[18] = 1;
    b[19] = 4;
    b[20] = 0x80; // digital, interface not named
    b[38..54].fill(1);
    b
}

fn sum(b: &mut [u8]) {
    let s = b.iter().take(127).fold(0u8, |a, c| a.wrapping_add(*c));
    b[127] = 0u8.wrapping_sub(s);
}

#[test]
fn every_synthetic_preset_decodes_like_its_builder_says() {
    for preset in emu_source::preset_names() {
        let spec = emu_source::preset(preset).unwrap();
        let bytes = emu_source::build_edid(&spec).unwrap();
        let e = decode(&bytes, 0).unwrap();
        assert!(e.checksums_ok, "{preset}");
        assert_eq!((e.base.manufacturer.as_str(), e.base.name.as_deref()), ("SYN", Some("SYNTHETIC")), "{preset}");
        assert_eq!(e.cta.hdr.is_some(), spec.hdr, "{preset}");
        let have = names(&bytes);
        // The builder encodes the first timing in detail and the CTA ones as video codes; others are not written.
        for t in spec.timings.iter().enumerate().filter(|(i, t)| *i == 0 || t.name.starts_with("cta:")).map(|x| x.1) {
            let hz = f64::from(t.pixel_clock_khz) * 1000.0 / (f64::from(t.htotal) * f64::from(t.vtotal));
            let want = format!("{}x{}@{}", t.hactive, t.vactive, hz.round());
            assert!(have.contains(&want), "{preset}: {want} not in {have:?}");
        }
    }
}

#[test]
fn established_standard_and_third_set() {
    let mut b = blank();
    b[35] = 0x80 | 0x20; // 720x400@70, 640x480@60
    b[37] = 0x80; // 1152x870@75
    b[38] = 0xD1; // 1920
    b[39] = 0xC0; // 16:9, 60 Hz
    b[54..60].copy_from_slice(&[0, 0, 0, 0xF7, 0, 0x0A]);
    b[60] = 0x01; // byte 6 bit 0: 1152x864@75
    sum(&mut b);
    assert_eq!(names(&b), ["1920x1080@60", "1152x870@75", "1152x864@75", "640x480@60", "720x400@70"]);
}

#[test]
fn cta_video_420_and_vendor_blocks() {
    let mut b = blank();
    b[126] = 1;
    sum(&mut b);
    let mut x = [0u8; 128];
    let data: &[u8] = &[
        0x42, 0x90, 97, // video: VIC 16 (native) and 97
        0xE2, 0x0E, 96, // 4:2:0 only: VIC 96
        0xE2, 0x0F, 0x02, // the second video code also takes 4:2:0
        0x67, 0x03, 0x0C, 0x00, 0x10, 0x00, 0x00, 0x3C, // HDMI, 300 MHz
        0xE6, 0x06, 0x05, 0x01, 0x8B, 0x60, 0x11, // HDR: SDR and PQ
    ];
    x[0] = 2;
    x[1] = 3;
    x[2] = 4 + data.len() as u8;
    x[4..4 + data.len()].copy_from_slice(data);
    sum(&mut x);
    let e = decode(&[b, x].concat(), 0).unwrap();
    assert_eq!(compact(&distinct(&e.modes())), "3840x2160@60,50y; 1920x1080@60");
    assert_eq!(e.cta.modes.iter().find(|m| m.vic == Some(97)).unwrap().ycbcr420, Some("also"));
    assert_eq!(e.cta.max_tmds_mhz.0, Some(300));
    assert_eq!(e.cta.hdr.as_ref().unwrap().eotf, ["SDR", "PQ"]);
    assert_eq!(e.declared_interface().0, "hdmi");
}

#[test]
fn displayid_type_one_timing() {
    let mut b = blank();
    b[126] = 1;
    sum(&mut b);
    let mut x = [0u8; 128];
    x[..8].copy_from_slice(&[0x70, 0x12, 23, 0, 0, 0x03, 0, 20]);
    let d = &mut x[8..28];
    for (at, v) in [(0, 53_324u32), (4, 3839), (6, 159), (12, 2159), (14, 61)] {
        d[at..at + 2].copy_from_slice(&(v as u16).to_le_bytes());
    }
    sum(&mut x);
    assert_eq!(names(&[b, x].concat()), ["3840x2160@60"]);
}

#[test]
fn serial_never_reaches_the_hash_without_serial_and_search_needs_a_good_sum() {
    let mut a = blank();
    a[12..16].copy_from_slice(&[9, 8, 7, 6]);
    sum(&mut a);
    let mut b = blank();
    b[12..16].copy_from_slice(&[1, 2, 3, 4]);
    sum(&mut b);
    let (x, y) = (decode(&a, 0).unwrap(), decode(&b, 0).unwrap());
    assert_ne!(x.sha256, y.sha256);
    assert_eq!(x.sha256_no_serial, y.sha256_no_serial);
    let mut hay = vec![0xAA; 16];
    hay.extend_from_slice(&a);
    b[127] ^= 1;
    hay.extend_from_slice(&b);
    let found = find_all(&hay);
    assert_eq!((found.len(), found[0].offset), (1, 16));
}

#[test]
fn displayid_type_two_timing() {
    let mut b = blank();
    b[126] = 1;
    sum(&mut b);
    let mut x = [0u8; 128];
    x[..8].copy_from_slice(&[0x70, 0x12, 14, 0, 0, 0x04, 0, 11]);
    // 2560x1440, 160 and 41 blank, 241.50 MHz
    let clock = 24_149u32.to_le_bytes();
    x[8..19].copy_from_slice(&[clock[0], clock[1], clock[2], 0, 0x3F, 0x27, 0, 0x9F, 0x05, 40, 0]);
    sum(&mut x);
    assert_eq!(names(&[b, x].concat()), ["2560x1440@60"]);
}
