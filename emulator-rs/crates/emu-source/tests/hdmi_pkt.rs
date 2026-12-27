//! The HDMI packet builders against hand-computed bytes (CTA-861-G, HDMI 1.4b), and the receiver rows rules.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_source::{
    AviParams, Colorimetry, DpLink, DpRate, DrmParams, Format, Hdr, Range, SignalState, Timing, audio_if, avi,
    cd_of_depth, depth_of_cd, dp_rows, drm, gcp, gcp_depth_address, gcp_window, hdmi_rows, spd, tmds, vrr_spd,
    window_byte,
};

fn p(format: Format, colorimetry: Colorimetry, range: Range, vic: u8) -> AviParams {
    AviParams { format, colorimetry, range, vic }
}

#[test]
fn avi_infoframes_are_the_hand_computed_bytes() {
    // RGB, no colorimetry, default range, VIC 16: header 82 02 0D sums to 0x91, + 0x10 = 0xA1, checksum 0x5F.
    let f = avi(&p(Format::Rgb, Colorimetry::Bt709, Range::Default, 16));
    assert_eq!(f.bytes(), [0x82, 2, 13, 0x5F, 0, 0, 0, 0x10, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
    // YCbCr 4:4:4: Y = 2 (PB1 0x40), BT.709 C = 2 (PB2 0x80), VIC 97 (0x61): 0x91 + 0x40 + 0x80 + 0x61 = 0x1B2.
    let f = avi(&p(Format::Ycbcr444, Colorimetry::Bt709, Range::Limited, 97));
    assert_eq!(f.payload[..5], [0x40, 0x80, 0, 0x61, 0]);
    assert_eq!(f.checksum(), 0x4E);
    // 4:2:0 (Y = 3), BT.2020 (C = 3, EC = 6), full range (YQ = 1): 0x91 + 0x221 = 0x2B2.
    let f = avi(&p(Format::Ycbcr420, Colorimetry::Bt2020, Range::Full, 97));
    assert_eq!(f.payload[..5], [0x60, 0xC0, 0x60, 0x61, 0x40]);
    assert_eq!(f.checksum(), 0x4E);
    // 4:2:2 is Y = 1; RGB limited Q = 1, RGB full Q = 2 (PB3 bits 3:2).
    assert_eq!(avi(&p(Format::Ycbcr422, Colorimetry::Bt601, Range::Limited, 4)).payload[..2], [0x20, 0x40]);
    assert_eq!(avi(&p(Format::Rgb, Colorimetry::Srgb, Range::Limited, 16)).payload[2], 0x04);
    let full = avi(&p(Format::Rgb, Colorimetry::Srgb, Range::Full, 16));
    assert_eq!((full.payload[2], full.checksum()), (0x08, 0x57));
    // Adobe RGB is opRGB: C = 3, EC = 4.
    assert_eq!(avi(&p(Format::Rgb, Colorimetry::AdobeRgb, Range::Default, 0)).payload[1..3], [0xC0, 0x40]);
}

#[test]
fn every_infoframe_sums_to_zero() {
    let frames = [
        avi(&p(Format::Ycbcr444, Colorimetry::Bt2020, Range::Full, 97)),
        drm(&DrmParams::bt2020(2)),
        spd("ACME", "Test", 8),
        vrr_spd(48, 144, true, false),
        audio_if(1, 0),
    ];
    for f in frames {
        let sum = f.bytes().iter().fold(0u8, |a, b| a.wrapping_add(*b));
        assert_eq!(sum, 0, "type {:#04x}", f.kind);
        assert_eq!(usize::from(f.length()), f.payload.len());
    }
}

#[test]
fn gcp_colour_depth_nibble() {
    for (depth, cd) in [(8, 0), (10, 5), (12, 6), (16, 7), (6, 0)] {
        assert_eq!(cd_of_depth(depth), cd);
        assert_eq!(gcp_window(depth, false), [0, cd]);
    }
    assert_eq!([0, 4, 5, 6, 7, 1].map(depth_of_cd), [Some(8), Some(8), Some(10), Some(12), Some(16), None]);
    assert_eq!(depth_of_cd(0x15), Some(10), "only the low nibble is the depth (the high nibble is the phase)");
    let packet = gcp(10, true);
    assert_eq!((packet.len(), packet[..5].to_vec()), (31, vec![3, 0, 0, 1, 5]));
    assert_eq!(gcp_depth_address(0), Some(0xA02E_6055));
    assert_eq!(gcp_depth_address(1), Some(0xA02E_6455));
    assert_eq!(gcp_depth_address(2), Some(0xA02E_6855));
    assert_eq!(gcp_depth_address(3), Some(0xA02E_6C55));
    assert_eq!(gcp_depth_address(4), None);
}

#[test]
fn drm_spd_and_audio_frames() {
    let d = drm(&DrmParams::bt2020(2));
    assert_eq!((d.kind, d.version, d.length(), d.checksum()), (0x87, 1, 26, 0x91));
    assert_eq!(d.payload[..8], [2, 0, 72, 138, 8, 57, 52, 33], "PQ, type 1, red 35400 and 14600, green x 8500");
    assert_eq!(d.payload[18..22], [232, 3, 50, 0], "peak 1000 and black 50 (0.005 cd/m2)");
    assert_eq!(d.payload[22..], [232, 3, 144, 1], "MaxCLL 1000, MaxFALL 400");
    let s = spd("ACME", "Test", 8);
    assert_eq!((s.kind, s.length(), s.checksum()), (0x83, 25, 0xA5));
    assert_eq!(s.payload[..12], [65, 67, 77, 69, 0, 0, 0, 0, 84, 101, 115, 116]);
    assert_eq!(s.payload[24], 8);
    let v = vrr_spd(48, 144, true, false);
    assert_eq!((v.payload[..8].to_vec(), v.checksum()), (vec![0x1A, 0, 0, 0, 0, 3, 48, 144], 0x86));
    let a = audio_if(1, 0);
    assert_eq!((a.bytes()[..5].to_vec(), a.checksum()), (vec![0x84, 1, 10, 0x61, 0x10], 0x61));
}

fn state(timing: &str) -> SignalState {
    SignalState::new(Timing::named(timing, "t").unwrap())
}

fn value(rows: &[emu_source::Row], address: u32) -> Option<u8> {
    rows.iter().find(|r| r.address == address).map(|r| r.value)
}

#[test]
fn the_receiver_rows_follow_the_rules() {
    assert_eq!(
        [0, 1, 2, 3, 4, 5].map(|i| window_byte(0xA02E_6100, i)),
        [0x6100, 0x6101, 0x6104, 0x6105, 0x6108, 0x6109].map(|a| 0xA02E_0000 + a)
    );
    let mut s = state("cta:97");
    assert_eq!(tmds(&s), (594_000, true));
    s.format = Format::Ycbcr420;
    assert_eq!(tmds(&s), (297_000, false));
    s.format = Format::Ycbcr422;
    s.depth = 12;
    assert_eq!(tmds(&s).0, 594_000, "4:2:2 stays in its 24 bit container");
    let mut s = state("cta:16");
    s.depth = 10;
    s.hdr = Hdr::Hdr10;
    let rows = hdmi_rows(&s, 0).unwrap();
    assert_eq!(value(&rows.rows, 0xA02E_6055), Some(5), "CD 5 is 10 bit");
    assert!(rows.arms.contains(&(0xA02E_6004, 0x10)) && rows.arms.contains(&(0xA02E_6008, 0x4000)));
    // The firmware reads the window pair-swapped: length, version, EOTF at window byte 2 (0xA02E_6384), checksum.
    assert_eq!(value(&rows.rows, 0xA02E_6384), Some(2));
    assert_eq!((value(&rows.rows, 0xA02E_6380), value(&rows.rows, 0xA02E_6381)), (Some(26), Some(1)));
    let rx1 = hdmi_rows(&s, 1).unwrap();
    assert_eq!(value(&rx1.rows, 0xA02E_6455), Some(5));
    let rx3 = hdmi_rows(&s, 3).unwrap();
    assert_eq!(value(&rx3.rows, 0xA02E_6C55), Some(5));
    assert_eq!(value(&rx3.rows, 0xA02E_3A04), Some(1), "PHY bank of receiver 3 is receiver 0 plus 0x1600");
    assert!(rx3.arms.contains(&(0xA02E_10C8, 0x8888)));
    assert!(hdmi_rows(&s, 4).is_err());
    s.depth = 16;
    s.timing = Timing::named("cta:97", "t").unwrap();
    let e = hdmi_rows(&s, 0).unwrap_err().to_string();
    assert!(e.contains("HDMI 2.0 limit"), "{e}");
}

#[test]
fn the_dp_packet_page_carries_the_drm_frame_only_for_hdr() {
    // Rx 1 page base 0xa02c4e40 + 0x200; the EOTF is window byte 2 (0xa02c5044); an SDR state has no page rows.
    let link = DpLink { rate: DpRate::Hbr2, lanes: 4 };
    let mut s = state("cta:97");
    let sdr = dp_rows(&s, &link).unwrap();
    assert_eq!(sdr.len(), 33, "the non-HDR rows are unchanged");
    assert!(sdr.iter().all(|r| !(0xA02C_5040..0xA02C_5080).contains(&r.address)));
    for (hdr, eotf) in [(Hdr::Hdr10, 2), (Hdr::Hlg, 3)] {
        s.hdr = hdr;
        let rows = dp_rows(&s, &link).unwrap();
        assert_eq!(value(&rows, 0xA02C_5044), Some(eotf));
        assert_eq!((value(&rows, 0xA02C_5040), value(&rows, 0xA02C_5041)), (Some(0), Some(1)));
        assert_eq!(&rows[..sdr.len()], &sdr[..], "the 4K60 rows come first and are unchanged");
        assert_eq!(rows.len() - sdr.len(), 28, "two header bytes and PB1..PB26");
    }
}
