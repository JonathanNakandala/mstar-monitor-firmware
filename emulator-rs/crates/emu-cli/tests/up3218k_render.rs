//! The menu pictures of the Dell UP3218K. The two OSD maps name partitions 0811 and 0821, so `emu keys --osd-map ... --osd-render`
//! draws the menu from the board's own bitmaps and strings. Ignored by default: boots about 126M instructions per image and needs
//! the update files.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{code, emu, scratch, stdout};
use emu_testkit::repo_file;
use serde_json::Value;

const WALK: &str = "plug\nwait 9000\nmark settled\ntap ok\ntap ok\ntap down\ntap up\ntap back\n";
/// Board, image file.
const IMAGES: [(&str, &str); 2] = [
    ("dell-up3218k", "dell-up3218k_M2T204_update-image_dc25f35062a5.bin"),
    ("dell-up3218k-m2t102", "dell-up3218k_M2T102_update-image_5b6a81d04eb8.bin"),
];

#[test]
fn the_maps_name_their_partitions() {
    for (board, _) in IMAGES {
        let text = std::fs::read_to_string(repo_file(&format!("emulator-rs/data/osd/{board}.json")).unwrap()).unwrap();
        let v: Value = serde_json::from_str(&text).unwrap();
        assert_eq!(
            (v["partitions"]["bitmaps"].as_str(), v["partitions"]["strings"].as_str()),
            (Some("0811"), Some("0821"))
        );
        assert!(emu_osd::OsdMap::parse(&text).is_ok(), "{board}");
    }
}

fn digests(text: &str) -> Vec<String> {
    text.lines()
        .filter_map(|l| l.split("rgba_sha256 ").nth(1))
        .map(|d| d.split_whitespace().next().unwrap().to_owned())
        .collect()
}

#[test]
#[ignore = "boots about 126M instructions per image, needs the local firmware library"]
fn both_images_render_every_kind_of_draw() {
    for (board, file) in IMAGES {
        let Some(image) = repo_file(&format!("firmware-library/extracted/up3218k/{file}")) else { continue };
        let dir = scratch(&format!("up3218k_{board}"));
        let (keys, log, out) = (dir.join("walk.keys"), dir.join("log.json"), dir.join("pics"));
        std::fs::write(&keys, WALK).unwrap();
        let map = repo_file(&format!("emulator-rs/data/osd/{board}.json")).unwrap();
        let o = emu(&[
            "keys",
            image.to_str().unwrap(),
            "--script",
            keys.to_str().unwrap(),
            "--lines",
            "none",
            "--osd-map",
            map.to_str().unwrap(),
            "--osd-log",
            log.to_str().unwrap(),
            "--osd-full",
            "--osd-render",
            out.to_str().unwrap(),
            "--osd-frames",
            "--osd-crop",
            "0,0,8,8",
        ]);
        assert_eq!(code(&o), 0, "{}", stdout(&o));
        let text = stdout(&o);
        for kind in [2, 3, 4, 5, 6] {
            let line = text
                .lines()
                .find(|l| l.starts_with(&format!("kind {kind}:")))
                .unwrap_or_else(|| panic!("{board}: kind {kind}"));
            let n: Vec<&str> = line.split(|c: char| !c.is_ascii_digit()).filter(|s| !s.is_empty()).collect();
            assert_eq!(n[1], n[2], "{board}: every kind {kind} call painted: {line}");
        }
        assert_eq!(digests(&text).len(), 7, "{board}: six marker frames and the end");
    }
}
