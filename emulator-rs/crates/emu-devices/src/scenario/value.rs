//! Reading the value text of a scenario `sets` entry. The spec writes them as short prose (`0x8888 once at plug`,
//! `PB1 = 0x40 (Y=2), PB4 VIC 0x61`, `1 (unplug), then 0 (replug)`); these functions pull the numbers out and leave the
//! meaning to the register's role.

use super::spec::parse_num;

fn tokens(text: &str) -> impl Iterator<Item = &str> {
    text.split_whitespace().map(|t| t.trim_matches(|c: char| matches!(c, ',' | ';' | '(' | ')' | '[' | ']' | ':')))
}

/// The first number (`0x..` or decimal) of the text.
#[must_use]
pub(super) fn first_number(text: &str) -> Option<u32> {
    tokens(text).find_map(parse_num)
}

/// The first `0x..` number of the text.
#[must_use]
pub(super) fn first_hex(text: &str) -> Option<u32> {
    tokens(text).filter(|t| t.starts_with("0x")).find_map(parse_num)
}

/// The first number after the word `label` (`MISC1 0x00`).
#[must_use]
pub(super) fn after_label(text: &str, label: &str) -> Option<u32> {
    let rest = text.split_once(label)?.1;
    tokens(rest).find_map(|t| t.trim_start_matches('=').parse::<u32>().ok().or_else(|| parse_num(t)))
}

/// `bit N` at the start of the text: the mask `1 << N`.
#[must_use]
pub(super) fn bit_mask(text: &str) -> Option<u32> {
    let rest = text.trim_start().strip_prefix("bit ")?;
    let n: u32 = rest.split(|c: char| !c.is_ascii_digit()).next()?.parse().ok()?;
    1u32.checked_shl(n)
}

/// A value that changes over a scenario (`1 (unplug), then 0 (replug)`): one number per `then` part.
#[must_use]
pub(super) fn phases(text: &str) -> Vec<u32> {
    text.split(" then ").filter_map(first_number).collect()
}

/// An edit of a packet window.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Edit {
    /// Byte `.0` of the window becomes `.1`.
    Set(u32, u8),
    /// Bits `.1` are or-ed into byte `.0` (fields written on top of a base row).
    Or(u32, u8),
}

fn list_after_equals(text: &str) -> Vec<Edit> {
    let body = text.split_once('=').map_or("", |p| p.1);
    let body = body.split('(').next().unwrap_or("");
    let bytes = tokens(body).filter_map(|t| match t {
        "xx" => Some(0),
        _ => u8::from_str_radix(t.strip_prefix("0x").unwrap_or(t), 16).ok(),
    });
    bytes.enumerate().map(|(i, b)| Edit::Set(i as u32, b)).collect()
}

fn clause(index: u32, body: &str, out: &mut Vec<Edit>) {
    if let Some(v) = first_hex(body) {
        out.push(Edit::Set(index - 1, v as u8));
        return;
    }
    // Fields given by name on top of a base row: the AVI C (PB2 bits 7:6) and EC (PB3 bits 6:4).
    for (label, pb, shift) in [("EC", 3, 4), ("C=", 2, 6)] {
        let named = index == pb && body.trim_start().starts_with(label);
        if let Some(v) = after_label(body, label).filter(|_| named) {
            out.push(Edit::Or(index - 1, (v as u8) << shift));
        }
    }
}

/// The edits of a packet-window value. Forms of the spec: a list after `=` (`PB1..PB6 = 1A 00 00 xx xx 01`), clauses per
/// payload byte (`PB1 = 0x40 (Y=2), PB4 VIC 0x61`, `PB3 EC = 6`), `CD n` (general control), `EOTF n` and `type n` (the
/// HDR static metadata InfoFrame), or plain `0x..` numbers in window order.
#[must_use]
pub(super) fn packet_edits(text: &str) -> Vec<Edit> {
    if text.contains("..PB") {
        return list_after_equals(text);
    }
    if text.starts_with("PB") {
        let mut out = Vec::new();
        for part in text.split("PB").skip(1) {
            let digits: String = part.chars().take_while(char::is_ascii_digit).collect();
            if let Ok(n) = digits.parse::<u32>() {
                clause(n, &part[digits.len()..], &mut out);
            }
        }
        return out;
    }
    let mut out: Vec<Edit> = Vec::new();
    if text.contains("metadata type") || text.contains("EOTF") {
        // The HDR static metadata InfoFrame: byte 0 is the EOTF, byte 1 the descriptor id (type 1 is id 0, CTA-861.3).
        if let Some(v) = after_label(text, "EOTF") {
            out.push(Edit::Set(0, (v & 0xF) as u8));
        }
        if let Some(v) = after_label(text, "metadata type") {
            out.push(Edit::Set(1, (v.saturating_sub(1) & 0xF) as u8));
        }
        return out;
    }
    let head = text.split("CD").next().unwrap_or("");
    for (i, t) in tokens(head).filter(|t| t.starts_with("0x")).filter_map(parse_num).enumerate() {
        out.push(Edit::Set(i as u32, t as u8));
    }
    if let Some(v) = after_label(text, "CD") {
        out.push(Edit::Set(1, (v & 0xF) as u8));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn numbers_come_out_of_prose() {
        assert_eq!(first_number("0x8888 once at plug"), Some(0x8888));
        assert_eq!(first_number("1 (unplug), then 0"), Some(1));
        assert_eq!(bit_mask("bit 3 pulse at the transition"), Some(8));
        assert_eq!(bit_mask("0x0008 (+0x0010 if GCP is sent)"), None);
        assert_eq!(phases("1 (unplug), then 0 (replug)"), [1, 0]);
        assert_eq!(phases("0 then 0x40"), [0, 0x40]);
        assert_eq!(after_label("MISC0 0x21, MISC1 0x00 (RGB)", "MISC1"), Some(0));
        assert_eq!(after_label("MISC0 0x21, MISC1 0x00 (RGB)", "MISC0"), Some(0x21));
    }

    #[test]
    fn avi_forms_of_the_spec() {
        let all = packet_edits("PB1..PB5 = 0x00 0x00 0x00 VIC 0x10 0x00 (RGB, no colorimetry, VIC 16)");
        assert_eq!(all[3], Edit::Set(3, 0x10));
        assert_eq!(all.len(), 5);
        let k = packet_edits("PB1 = 0x40 (Y=2), PB2 = 0x80 (C=2, BT.709), PB4 VIC 0x61");
        assert_eq!(k, [Edit::Set(0, 0x40), Edit::Set(1, 0x80), Edit::Set(3, 0x61)]);
        let d = packet_edits("PB1 = 0x00 (RGB), PB4 = VIC 95 (0x5F, 3840x2160p30)");
        assert_eq!(d, [Edit::Set(0, 0), Edit::Set(3, 0x5F)]);
        let h = packet_edits("PB2 C=3 extended, PB3 EC = 6 (BT.2020) typical for HDR10 [I]");
        assert_eq!(h, [Edit::Or(1, 0xC0), Edit::Or(2, 0x60)]);
    }

    #[test]
    fn other_packet_forms() {
        assert_eq!(packet_edits("PB1..PB6 = 1A 00 00 xx xx 01 (PB6 bit 0)")[5], Edit::Set(5, 1));
        assert_eq!(packet_edits("0x00 / CD 4"), [Edit::Set(0, 0), Edit::Set(1, 4)]);
        assert_eq!(packet_edits("0x00, 0x00"), [Edit::Set(0, 0), Edit::Set(1, 0)]);
        let drm = packet_edits("EOTF 2 (ST 2084 PQ), static metadata type 1, primaries");
        assert_eq!(drm, [Edit::Set(0, 2), Edit::Set(1, 0)], "type 1 is descriptor id 0");
    }
}
