//! `load` with `eeprom` and the `eeprom` op, on the synthetic board.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;
use common::{Dir, fixtures, transcript};
use emu_testkit::repo_file;
use serde_json::Value;

#[test]
fn a_bad_eeprom_request_is_refused() {
    let dir = Dir::new("eeprom");
    let (flash, board) = fixtures(&dir.0);
    let short = dir.0.join("short.bin");
    std::fs::write(&short, [0u8; 16]).unwrap();
    let input = concat!(
        r#"{"op":"load","image":"{FLASH}","board":"{BOARD}","eeprom":"{SHORT}"}"#,
        "\n",
        r#"{"op":"load","image":"{FLASH}","board":"{BOARD}","eeprom":"{SHORT}","keep_eeprom":true}"#,
        "\n",
        r#"{"op":"eeprom","path":"x.bin"}"#,
        "\n",
    );
    let out = transcript(
        input,
        &dir.0.join("scratch"),
        &[
            ("{FLASH}", flash.to_str().unwrap()),
            ("{BOARD}", board.to_str().unwrap()),
            ("{SHORT}", short.to_str().unwrap()),
        ],
    );
    assert!(out[0].contains("EEPROM image must be"), "{}", out[0]);
    assert!(out[1].contains("exclude each other"), "{}", out[1]);
    assert!(out[2].contains("\"ok\":false"), "{}", out[2]);
}

#[test]
fn a_board_whose_settings_memory_was_not_checked_is_refused() {
    let dir = Dir::new("eeprom_board");
    let (flash, board) = fixtures(&dir.0);
    let chip = dir.0.join("chip.bin");
    std::fs::write(&chip, vec![0xffu8; 0x2_0000]).unwrap();
    let out = transcript(
        r#"{"op":"load","image":"{FLASH}","board":"{BOARD}","eeprom":"{CHIP}"}"#,
        &dir.0.join("scratch"),
        &[
            ("{FLASH}", flash.to_str().unwrap()),
            ("{BOARD}", board.to_str().unwrap()),
            ("{CHIP}", chip.to_str().unwrap()),
        ],
    );
    assert!(out[0].contains("known for dell-up2718q, dell-up2718q-update, dough-spectrum-one only"), "{}", out[0]);
}

/// Dough ES07D03 Beta 03 on a blank chip: the firmware fills it, a message and a menu press are saved, and both are there
/// after a restart. The offsets are places in the settings block; only the change matters here.
#[test]
fn the_dough_keeps_its_settings_over_a_restart() {
    const RAM: u32 = 0x48_24d0;
    let name = "dough-spectrum-one_es07d03-Beta-03_update-image_d9be1e1c7aad.bin";
    let Some(image) = repo_file(&format!("firmware-library/mstar/mst9u4/dough-spectrum-one/{name}")) else {
        eprintln!("skipped: no {name}");
        return;
    };
    let load =
        |more: &str| format!(r#"{{"op":"load","image":"{{IMAGE}}","osd":"off","effects":{{"devices":true}}{more}}}"#);
    let key = |k: &str| format!(r#"{{"op":"key","key":"code_{k}","action":"tap","hold":300,"gap":1500}}"#);
    let run = r#"{"op":"run","ticks":5000}"#.to_owned();
    let settings = format!(r#"{{"op":"mem","address":{RAM},"length":256}}"#);
    let mut lines = vec![load(""), run.clone(), settings.clone()];
    lines.extend(["fd", "fd", "fd", "ef", "fb"].map(key));
    lines.push(r#"{"op":"ddc","payload":"0310001e","allow_writes":true}"#.into());
    lines.extend([run.clone(), run.clone(), settings.clone()]);
    lines.extend([load(r#","keep_eeprom":true"#), run, settings, r#"{"op":"ddc","payload":"0110"}"#.into()]);
    let dir = Dir::new("eeprom_dough");
    let out = transcript(&lines.join("\n"), &dir.0.join("scratch"), &[("{IMAGE}", image.to_str().unwrap())]);
    let v: Vec<Value> = out.iter().map(|l| serde_json::from_str(l).unwrap()).collect();
    assert!(v.iter().all(|r| r["ok"] == true), "{out:#?}");
    let blocks: Vec<&str> =
        v.iter().filter(|r| r["op"] == "mem").map(|r| r["result"]["hex"].as_str().unwrap()).collect();
    let at = |n: usize, offset: usize| &blocks[n][2 * offset..2 * offset + 2];
    assert_eq!((at(0, 0), at(0, 0x46), at(0, 0xc4)), ("b8", "aa", "c1"), "a blank chip gets the defaults");
    assert_eq!((at(0, 0x91), at(1, 0x91), at(2, 0x91)), ("32", "1e", "1e"), "brightness by message");
    assert_ne!(at(0, 0xaf), at(1, 0xaf), "the menu press changed something");
    assert_eq!((at(1, 0xae), at(1, 0xaf)), (at(2, 0xae), at(2, 0xaf)), "and it is kept");
    assert!(
        v.last().unwrap()["result"]["reply"].as_str().unwrap().starts_with("8802001000006400"),
        "{}",
        out.last().unwrap()
    );
    assert_eq!(&v.last().unwrap()["result"]["reply"].as_str().unwrap()[14..18], "001e");
}
