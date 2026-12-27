//! String census of an application image: counts of printable ASCII runs per category and keyword.
//!
//! Only counts leave this module. A string belongs to the first category (in table order) that has a keyword among
//! its alphanumeric tokens; keyword counters count every string that has the keyword.

use std::collections::BTreeMap;

/// Shortest printable run counted as a string.
pub const MIN_LEN: usize = 6;

/// Category table: name and keywords. A keyword matches a token when equal, or, for keywords of 5 or more letters,
/// when the token starts with it.
pub const CATEGORIES: &[(&str, &[&str])] = &[
    ("panel_link", &["edp", "lvds", "vbyone", "tcon", "dptx", "panel", "mipi"]),
    ("refresh_sync", &["freesync", "adaptive", "vrr", "gsync", "overdrive", "refresh", "framesync", "hz"]),
    ("backlight", &["backlight", "pwm", "dimming", "led", "fald", "zone"]),
    ("power", &["power", "standby", "sleep", "dpms", "wake"]),
    ("input_port", &["hdmi", "displayport", "dp", "dvi", "vga", "thunderbolt", "typec", "usbc"]),
    ("usb", &["usb", "hub"]),
    ("audio", &["audio", "speaker", "headphone", "earphone", "volume", "mute"]),
    ("sensor", &["gyro", "temperature", "thermal", "ambient", "sensor", "fan"]),
    ("hdr_colour", &["hdr", "hlg", "gamma", "colour", "color", "srgb", "calibration"]),
    ("ddc_edid", &["ddc", "edid", "vcp", "mccs"]),
    ("osd", &["osd", "menu", "zui"]),
    ("debug", &["assert", "debug", "uart", "printf", "panic", "error", "fail"]),
    ("protected", &["hdcp", "rsa", "sha", "aes", "secure", "signature"]),
];

/// Printable ASCII runs of at least [`MIN_LEN`] bytes, as byte ranges `(start, end)`.
#[must_use]
pub fn runs(data: &[u8]) -> Vec<(usize, usize)> {
    let mut out = Vec::new();
    let mut start: Option<usize> = None;
    for (i, b) in data.iter().enumerate() {
        if (0x20..0x7f).contains(b) {
            start.get_or_insert(i);
        } else if let Some(s) = start.take()
            && i - s >= MIN_LEN
        {
            out.push((s, i));
        }
    }
    if let Some(s) = start
        && data.len() - s >= MIN_LEN
    {
        out.push((s, data.len()));
    }
    out
}

fn token_matches(token: &str, kw: &str) -> bool {
    token == kw || (kw.len() >= 5 && token.starts_with(kw))
}

/// Keywords of the table found in `text`, as `(category index, keyword)`.
#[must_use]
pub fn hits(text: &str) -> Vec<(usize, &'static str)> {
    let lower = text.to_ascii_lowercase();
    let tokens: Vec<&str> = lower.split(|c: char| !c.is_ascii_alphanumeric()).filter(|t| !t.is_empty()).collect();
    let mut out = Vec::new();
    for (ci, (_, kws)) in CATEGORIES.iter().enumerate() {
        for kw in *kws {
            if tokens.iter().any(|t| token_matches(t, kw)) {
                out.push((ci, *kw));
            }
        }
    }
    out
}

/// Counts of one image.
#[derive(Debug, Default)]
pub struct StringCensus {
    /// Strings of at least [`MIN_LEN`] characters.
    pub total: u64,
    /// Strings per first-matching category.
    pub by_category: BTreeMap<&'static str, u64>,
    /// Strings per keyword.
    pub by_keyword: BTreeMap<(&'static str, &'static str), u64>,
    /// Strings that match no category.
    pub uncategorised: u64,
}

/// Count the strings of `data`.
#[must_use]
pub fn census(data: &[u8]) -> StringCensus {
    let mut c = StringCensus::default();
    for (s, e) in runs(data) {
        let Some(text) = data.get(s..e).and_then(|b| std::str::from_utf8(b).ok()) else { continue };
        c.total += 1;
        let h = hits(text);
        match h.first() {
            Some((ci, _)) => {
                if let Some((name, _)) = CATEGORIES.get(*ci) {
                    *c.by_category.entry(name).or_default() += 1;
                }
            }
            None => c.uncategorised += 1,
        }
        for (ci, kw) in h {
            if let Some((name, _)) = CATEGORIES.get(ci) {
                *c.by_keyword.entry((name, kw)).or_default() += 1;
            }
        }
    }
    c
}

/// TSV rows `family kind category keyword count tag`; every row is a count of a scan, tag `C`.
#[must_use]
pub fn rows(family: &str, c: &StringCensus) -> Vec<String> {
    let mut out = vec![
        format!("{family}\ttotal\t-\t-\t{}\tC", c.total),
        format!("{family}\tuncategorised\t-\t-\t{}\tC", c.uncategorised),
    ];
    for (name, n) in &c.by_category {
        out.push(format!("{family}\tcategory\t{name}\t-\t{n}\tC"));
    }
    for ((name, kw), n) in &c.by_keyword {
        out.push(format!("{family}\tkeyword\t{name}\t{kw}\t{n}\tC"));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_runs_and_categorises_by_first_matching_category() {
        let mut data = b"\0\0MST9U4_PanelFoo_eDP\0ab\0Backlight PWM duty\0\0Hello world and more\0".to_vec();
        data.extend_from_slice(&[0xff; 4]);
        let c = census(&data);
        assert_eq!(c.total, 3);
        assert_eq!(c.by_category.get("panel_link"), Some(&1));
        assert_eq!(c.by_category.get("backlight"), Some(&1));
        assert_eq!(c.by_keyword.get(&("backlight", "pwm")), Some(&1));
        assert_eq!(c.uncategorised, 1);
    }

    #[test]
    fn short_tokens_need_an_exact_match() {
        assert!(hits("calibrations done").iter().any(|(_, k)| *k == "calibration"), "long keywords match by prefix");
        assert!(hits("called disabled").is_empty(), "led and dp inside other words must not match");
    }
}
