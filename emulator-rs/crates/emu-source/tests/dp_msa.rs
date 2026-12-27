//! The MSA bytes of a `DisplayPort` source: colour format and range in MISC0, none for full-range RGB.
#![allow(clippy::unwrap_used)]

use emu_source::{DpLink, DpRate, SourceFile, dp_rows};

const MISC0: u32 = 0xA02C_3CB8;

fn misc0(signal: &str) -> Option<u8> {
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"dell-up2718q","devices":{{"d":{{"kind":"pc","link":"dp"}}}},
        "ports":{{"dp1":"d"}},"signals":{{"s":{signal}}},"timeline":[]}}"#
    );
    let file = SourceFile::parse(&text).unwrap();
    let rows = dp_rows(file.signals.get("s").unwrap(), &DpLink { rate: DpRate::Hbr2, lanes: 4 }).unwrap();
    rows.iter().find(|r| r.address == MISC0).map(|r| r.value)
}

#[test]
fn full_range_rgb_writes_no_msa_byte() {
    assert_eq!(misc0(r#"{"timing":"cta:16"}"#), None);
    assert_eq!(misc0(r#"{"timing":"cta:16","range":"full"}"#), None);
}

#[test]
fn range_and_format_are_in_misc0() {
    assert_eq!(misc0(r#"{"timing":"cta:16","range":"limited"}"#), Some(0x28));
    assert_eq!(misc0(r#"{"timing":"cta:16","range":"limited","depth":10}"#), Some(0x48));
    assert_eq!(misc0(r#"{"timing":"cta:16","format":"ycbcr422","range":"limited"}"#), Some(0x3A));
    assert_eq!(misc0(r#"{"timing":"cta:16","format":"ycbcr444","colorimetry":"bt601"}"#), Some(0x24));
}
