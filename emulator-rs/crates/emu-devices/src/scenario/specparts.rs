//! Helpers of the spec parser that are not about registers: the capture-engine section, the timing model, the field masks.

use super::spec::{items, parse_num, text};
use crate::inputsignal::Tag;
use serde_json::Value;
use std::collections::BTreeMap;

/// One `sets` entry of a scenario row (the value is the spec's own text).
#[derive(Clone, Debug)]
pub struct SetSpec {
    /// Register id (or free text for entries that are not registers).
    pub reg: String,
    /// Value text.
    pub value: String,
    /// Evidence tag.
    pub tag: Tag,
}

/// A scenario row.
#[derive(Clone, Debug)]
pub struct ScenarioSpec {
    /// Row id.
    pub id: String,
    /// Status in the spec (all `proposed`).
    pub status: String,
    /// Where the row applies.
    pub applies_to: String,
    /// The register entries.
    pub sets: Vec<SetSpec>,
}

/// A port of the spec.
#[derive(Clone, Debug)]
pub struct PortSpec {
    /// Record index.
    pub record_index: u32,
    /// `DP` or `HDMI`.
    pub class: String,
    /// Receiver index.
    pub rx_index: u32,
    /// First byte of the capture engine of the port.
    pub capture_base: u32,
}

/// One row of the spec's `capture_engine` section.
#[derive(Clone, Debug)]
pub struct CaptureField {
    /// Byte offset from the capture base of the port.
    pub offset: u32,
    /// Width in bytes.
    pub bytes: u32,
    /// How the value follows the mode: `const`, `vtotal`, `vactive-1`, `hactive/pixel_factor-1`, `htotal-1`.
    pub rule: String,
    /// The value of a `const` rule.
    pub value: u32,
    /// Port classes (`HDMI`, `DP`) the row is owned at (spec 1.2.0; the default is `HDMI`).
    pub blocks: Vec<String>,
}

/// How an HDMI port's pixel factor follows the 1/40 clock-ratio flag (spec 1.2.1): `map[0]` without, `map[1]` with.
#[derive(Clone, Debug, Default)]
pub struct HdmiFactor {
    /// Id of the register holding the flag.
    pub selector: String,
    /// Bit(s) of its first byte that select `map[1]`.
    pub mask: u8,
    /// The two factors.
    pub map: [u32; 2],
    /// The 4:2:0 doubling: the AVI byte (register id, byte index, mask, value) and the multiplier.
    pub ycbcr420: Option<(String, u32, u8, u8, u32)>,
}

/// The spec's capture-engine rows and the register that says how many pixels one capture clock carries.
#[derive(Clone, Debug, Default)]
pub struct CaptureSpec {
    /// The HDMI factor rule (spec 1.2.1); `None` in an older spec, which uses `pixel_register`.
    pub hdmi: Option<HdmiFactor>,
    /// Rows served for an HDMI mode.
    pub fields: Vec<CaptureField>,
    /// Id of the pixel-mode register.
    pub pixel_register: String,
    /// Pixels per capture clock for the codes 0..3 of bits 6:5 of that register.
    pub pixel_map: Vec<u32>,
}

/// The bits the spec names as fields (as the Python port does): `5:4`, `15,11,7,3`, `reg[3:0]`.
pub(super) fn field_mask(v: &Value) -> u8 {
    let mut mask = 0u32;
    for f in items(v, "fields") {
        let text = text(f, "bits");
        let bits = text.rsplit('[').next().unwrap_or("").trim_end_matches(']');
        let digits = |t: &str| t.trim().parse::<u32>().ok();
        match bits.split_once(':') {
            Some((hi, lo)) if bits.replace(':', "").chars().all(|c| c.is_ascii_digit()) => {
                // a reversed or out-of-range pair names no bits
                if let (Some(hi), Some(lo)) = (digits(hi), digits(lo))
                    && lo <= hi
                    && hi < 32
                {
                    mask |= (u32::MAX >> (31 - (hi - lo))) << lo;
                }
            }
            _ => bits.split(',').filter_map(digits).filter(|b| *b < 32).for_each(|b| mask |= 1 << b),
        }
    }
    (mask & 0xFF) as u8
}

/// `handle..0xNN` in a summary: the last handle of a register that spans several.
pub(super) fn summary_span(handle_text: &str, summary: &str, handle: u32) -> u32 {
    let Some((_, rest)) = summary.split_once(&format!("{handle_text}..")) else { return 0 };
    let Some(hex) = rest.strip_prefix("0x") else { return 0 };
    let digits: String = hex.chars().take_while(char::is_ascii_hexdigit).collect();
    u32::from_str_radix(&digits, 16).map_or(0, |last| (last + 1).saturating_sub(handle))
}

pub(super) fn timing(v: &Value) -> BTreeMap<String, u32> {
    let Some(t) = v.get("timing_model").and_then(Value::as_object) else { return BTreeMap::new() };
    t.iter().filter_map(|(k, x)| Some((k.clone(), x.get("value")?.as_u64()? as u32))).collect()
}

pub(super) fn capture(v: &Value) -> CaptureSpec {
    let Some(c) = v.get("capture_engine") else { return CaptureSpec::default() };
    let fields = items(c, "fields")
        .iter()
        .map(|f| CaptureField {
            offset: parse_num(text(f, "offset")).unwrap_or(0),
            bytes: f.get("bytes").and_then(Value::as_u64).unwrap_or(1) as u32,
            rule: text(f, "rule").to_owned(),
            value: parse_num(text(f, "value")).unwrap_or(0),
            blocks: f.get("blocks").and_then(Value::as_array).map_or_else(
                || vec!["HDMI".to_owned()],
                |a| a.iter().filter_map(|x| x.as_str().map(str::to_owned)).collect(),
            ),
        })
        .collect();
    let pf = c.get("pixel_factor");
    let map = pf.and_then(|p| p.get("map")).and_then(Value::as_object);
    let hdmi = pf.and_then(|p| p.get("hdmi")).map(|h| {
        let at = |k: &str| h.get("map").and_then(|m| m.get(k)).and_then(Value::as_u64).unwrap_or(1) as u32;
        HdmiFactor {
            selector: text(h, "selector").to_owned(),
            mask: parse_num(text(h, "mask")).unwrap_or(8) as u8,
            map: [at("0"), at("1")],
            ycbcr420: h.get("ycbcr420").map(|y| {
                let n = |k: &str| y.get(k).and_then(Value::as_u64).unwrap_or(0) as u32;
                (
                    text(y, "register").to_owned(),
                    n("byte"),
                    parse_num(text(y, "mask")).unwrap_or(0) as u8,
                    parse_num(text(y, "value")).unwrap_or(0) as u8,
                    n("multiplier").max(1),
                )
            }),
        }
    });
    let pixel_map = (0..4).map(|k| map.and_then(|m| m.get(&k.to_string())).and_then(Value::as_u64).unwrap_or(1) as u32);
    CaptureSpec {
        hdmi,
        fields,
        pixel_register: pf.map_or("", |p| text(p, "register")).to_owned(),
        pixel_map: pixel_map.collect(),
    }
}

#[cfg(test)]
mod field_mask_tests {
    use super::field_mask;
    use serde_json::json;

    #[test]
    fn a_reversed_or_out_of_range_bit_pair_names_no_bits() {
        let mask = |bits: &str| field_mask(&json!({"fields": [{"bits": bits}]}));
        assert_eq!((mask("5:4"), mask("31:0"), mask("reg[3:0]")), (0x30, 0xff, 0x0f));
        assert_eq!((mask("4:5"), mask("40:0"), mask("40:40")), (0, 0, 0));
    }
}
