//! The recognition table locator on a made-up table, and the UP2718Q image of the library when it is present (the
//! tests that need it pass without doing anything otherwise).

#![allow(clippy::unwrap_used, clippy::indexing_slicing, clippy::print_stderr)]

use edid_modes::image::{Kind, region};
use edid_modes::mode::{distinct, name};
use edid_modes::{edid, ports, timing, unread};
use std::path::Path;

/// The modes Windows lists for a UP2718Q behind a USB `DisplayPort` adapter.
const WINDOWS: [&str; 17] = [
    "640x480@60",
    "640x480@75",
    "720x400@70",
    "800x600@60",
    "800x600@75",
    "1024x768@60",
    "1024x768@75",
    "1152x864@75",
    "1280x800@60",
    "1280x1024@60",
    "1280x1024@75",
    "1600x1200@60",
    "1680x1050@60",
    "1920x1080@60",
    "1920x1200@60",
    "2048x1152@60",
    "3840x2160@60",
];

#[test]
fn an_unread_partition_is_reported_from_the_table_alone() {
    let mut data = vec![0u8; 0x2100];
    let at = 0x2000;
    data[at..at + 8].copy_from_slice(&mstar_image::TABLE_MAGIC);
    data[at + 13] = 1; // one entry
    data[at + 14..at + 24].copy_from_slice(&[0x01, 0x0F, 0, 0x12, 0, 0, 0, 0x0B, 0, 0]);
    let found = unread::partitions(&data, "KTC M27P20P").unwrap();
    assert_eq!((found.len(), found[0]["length"].as_u64()), (1, Some(0x000B_0000)));
    assert!(found[0]["reason"].as_str().unwrap().contains("not among those screened"));
    assert!(
        unread::partitions(&data, "Other").unwrap()[0]["reason"]
            .as_str()
            .unwrap()
            .contains("probably input chip firmware")
    );
}

#[test]
fn table_is_found_with_its_sizes() {
    let mut data = vec![0u8; 64];
    for (w, h) in [(640u16, 480u16), (1920, 1080)] {
        data.extend(w.to_le_bytes().into_iter().chain(h.to_le_bytes()));
    }
    let start = data.len();
    for i in 0..45u16 {
        let (id, hf, vf, ht, vt) = if i == 44 { (1, 281, 500, 2640, 1125) } else { (0, 315, 600, 800, 525) };
        for v in [15, 0, id, 0, hf, vf, ht, vt, 100, 30] {
            data.extend(u16::to_le_bytes(v));
        }
    }
    data.extend([0; 40]);
    let t = timing::locate(&data).unwrap();
    assert_eq!((t.offset, t.records.len()), (start, 45));
    assert_eq!(t.records[0].size, Some((640, 480)));
    assert!(t.records[44].interlaced && t.records[44].size == Some((1920, 1080)));
}

#[test]
fn up2718q_displayport_modes_cover_what_windows_lists() {
    let path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../../firmware-library/mstar/mst9u4/dell-up2718q/dell-up2718q_M2T102_update-image_8c11000b63e1.dat");
    let Ok(file) = emu_core::dump::read(path) else {
        eprintln!("skipped: no UP2718Q image");
        return;
    };
    let app = region(&file, Kind::Mstar).unwrap();
    let (_, list) = ports::assignments(ports::PROFILES, &app.sha256, &app.data).unwrap().unwrap();
    assert_eq!(list.len(), 16);
    for slot in ["slot 0x37", "slot 0x38", "slot 0x41", "slot 0x42"] {
        let at = list.iter().find(|a| a.key == slot).unwrap().edid_offset;
        let e = edid::decode(&app.data[at..], at).unwrap();
        let have: Vec<String> = distinct(&e.modes()).iter().map(|m| name(m.0)).collect();
        let missing: Vec<&str> = WINDOWS.iter().filter(|w| !have.iter().any(|h| h == *w)).copied().collect();
        assert!(missing.is_empty(), "{slot}: {missing:?} not in {have:?}");
    }
    assert_eq!(timing::locate(&app.data).unwrap().records.len(), 147);
}
