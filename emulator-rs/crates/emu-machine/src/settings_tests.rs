//! Default tier: parsing and the byte edits, on synthetic bytes. The effects in the firmware are not
//! checked here.

use super::*;

fn doc(settings: &str) -> String {
    format!(r#"{{"schema": "emu.settings/1", "board": "dell-up2718q", "settings": {settings}}}"#)
}

fn store() -> Vec<u8> {
    let mut s = vec![0x55u8; 0x2_0000];
    if let Some(m) = s.get_mut(MARKER_AT) {
        *m = MARKER;
    }
    s
}

fn changed(settings: &str) -> Vec<(usize, u8)> {
    let mut s = store();
    Settings::parse(&doc(settings)).and_then(|p| p.apply(&mut s)).map_or_else(
        |e| unreachable!("{e}"),
        |()| s.iter().zip(store()).enumerate().filter(|(_, (a, b))| **a != *b).map(|(i, (a, _))| (i, *a)).collect(),
    )
}

#[test]
fn an_empty_profile_changes_nothing() {
    assert_eq!(changed("{}"), vec![]);
}

#[test]
fn smart_hdr_changes_only_its_two_bits() {
    // 0x55 = on bit clear, vivid bit set
    assert_eq!(changed(r#"{"smart_hdr": "off"}"#), vec![]);
    assert_eq!(changed(r#"{"smart_hdr": "normal"}"#), vec![(HDR_FLAGS_AT, 0xC5)]);
    assert_eq!(changed(r#"{"smart_hdr": "vivid"}"#), vec![(HDR_FLAGS_AT, 0xD5)]);
}

#[test]
fn uniformity_is_the_three_per_preset_bits() {
    assert_eq!(changed(r#"{"uniformity": true}"#), vec![(UNIFORMITY_AT, 0x5F)]);
    assert_eq!(changed(r#"{"uniformity": false}"#), vec![(UNIFORMITY_AT, 0x51)]);
}

#[test]
fn brightness_and_preset_cover_every_input_inside_their_own_blocks() {
    let b = changed(r#"{"brightness": 40}"#);
    assert_eq!(b.len(), 12);
    assert!(b.iter().all(|&(at, v)| v == 40 && (0x0C89..0x0CE8).contains(&at)));
    let p = changed(r#"{"preset": "movie"}"#);
    assert_eq!(p.len(), 16);
    assert!(p.iter().all(|&(at, v)| v == 2 && (0x1CEB..0x1F1B).contains(&at)));
}

#[test]
fn factory_mode_is_two_bits_of_the_flag_word() {
    assert_eq!(changed(r#"{"factory_mode": true}"#), vec![(FACTORY_AT, 0x57)]);
    assert_eq!(changed(r#"{"factory_mode": false}"#), vec![(FACTORY_AT, 0x51)]);
}

#[test]
fn layout_and_inputs_are_one_byte_each() {
    let got = changed(r#"{"layout": "pbp", "main_input": "hdmi1", "sub_input": "mdp"}"#);
    assert_eq!(got, vec![(LAYOUT_AT, 2), (MAIN_INPUT_AT, 2), (SUB_INPUT_AT, 1)]);
    assert!(Settings::parse(&doc(r#"{"layout": "quad"}"#)).is_err());
    assert!(Settings::parse(&doc(r#"{"main_input": 1}"#)).is_err());
}

#[test]
fn a_store_without_the_marker_is_refused() {
    let mut s = vec![0xFF; 0x2_0000];
    assert!(Settings::default().apply(&mut s).is_err());
}

#[test]
fn unknown_names_and_values_are_refused() {
    for bad in [
        r#"{"contrast": 3}"#,
        r#"{"preset": "cinema"}"#,
        r#"{"brightness": 101}"#,
        r#"{"brightness": "50"}"#,
        r#"{"uniformity": 1}"#,
        r#"{"smart_hdr": true}"#,
    ] {
        assert!(Settings::parse(&doc(bad)).is_err(), "{bad}");
    }
    assert!(Settings::parse(r#"{"schema": "emu.settings/1", "board": "other", "settings": {}}"#).is_err());
    let extra = r#"{"schema": "emu.settings/1", "board": "dell-up2718q", "settings": {}, "eeprom": "00"}"#;
    assert!(Settings::parse(extra).is_err());
}
