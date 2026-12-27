//! The packet status bytes a source on an HDMI port serves (write-one-to-clear in the receiver, so a byte no
//! packet arms reads 0, not the firmware's own clear value), the DRM EOTF byte through HDR mode changes, and the
//! vendor specific `InfoFrame`'s received flag.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use emu_source::{SourceFile, embedded_map, lower_events};

const BOARD: &str = "dell-up2718q";

/// The rows each post attaches, for one HDMI port that plugs `order[0]` and then changes to each of the others.
fn posts(port: &str, order: &[&str]) -> Vec<Vec<(u32, u8)>> {
    let mut timeline = vec![format!(r#"{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"{}"}}"#, order[0])];
    for (n, s) in (1u32..).zip(&order[1..]) {
        timeline.push(format!(r#"{{"at":{{"ticks":{}}},"do":"mode","port":"{port}","signal":"{s}"}}"#, n * 1000));
    }
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"{BOARD}","devices":{{"d":{{"kind":"pc","link":"hdmi"}}}},
        "ports":{{"{port}":"d"}},"signals":{{"sdr":{{"timing":"cta:16"}},"pq":{{"timing":"cta:16","hdr":"hdr10"}},
        "hlg":{{"timing":"cta:16","hdr":"hlg"}},"dv":{{"timing":"cta:16","hdr":"dolby_vision_flag"}}}},"timeline":[{}]}}"#,
        timeline.join(",")
    );
    let file = SourceFile::parse(&text).unwrap();
    let map = embedded_map(BOARD).unwrap().unwrap();
    lower_events(&file, &map).unwrap().events.into_iter().filter_map(|e| e.rows).collect()
}

fn value(rows: &[(u32, u8)], address: u32) -> Option<u8> {
    rows.iter().find(|r| r.0 == address).map(|r| r.1)
}

#[test]
fn every_status_byte_is_served_and_only_armed_bits_are_set() {
    for (port, base) in [("hdmi1", 0xA02E_6000u32), ("hdmi2", 0xA02E_6400)] {
        let p = posts(port, &["sdr", "pq", "sdr"]);
        assert_eq!(p.len(), 3, "{port}");
        for (rows, hdr_bit) in p.iter().zip([0u8, 0x40, 0]) {
            assert_eq!(value(rows, base + 4), Some(0x08), "{port}: AVI only");
            assert_eq!(value(rows, base + 5), Some(0), "{port}: packet types 8..15 are not received");
            assert_eq!(value(rows, base + 9), Some(hdr_bit), "{port}: HDR received only with a DRM packet");
        }
    }
}

#[test]
fn the_eotf_byte_follows_every_hdr_change() {
    let p = posts("hdmi1", &["pq", "hlg", "pq", "sdr", "hlg"]);
    let eotf: Vec<Option<u8>> = p.iter().map(|r| value(r, 0xA02E_6384)).collect();
    assert_eq!(eotf, [Some(2), Some(3), Some(2), None, Some(3)]);
}

#[test]
fn a_vendor_infoframe_is_a_received_flag_with_no_window_rows() {
    for (port, base) in [("hdmi1", 0xA02E_6000u32), ("hdmi2", 0xA02E_6400)] {
        let p = posts(port, &["dv", "sdr"]);
        assert_eq!(p.len(), 2, "{port}");
        for (rows, flags) in p.iter().zip([0x88u8, 0x08]) {
            assert_eq!(value(rows, base + 4), Some(flags), "{port}");
            assert!(rows.iter().all(|r| !(base + 0xC0..base + 0x100).contains(&r.0)), "{port}: window rows");
        }
    }
}
