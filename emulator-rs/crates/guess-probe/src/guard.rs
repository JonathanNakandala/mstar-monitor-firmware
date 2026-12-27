//! Registers that are never perturbed: the refused spans of `data/boards/refused_spans.json` widened to whole banks
//! (mailbox, secure-processor doorbell, interrupt and release, HDMI/DP HDCP engines). Unknown means protected.

/// The 16-bit register handle of a byte address.
pub(crate) fn handle(addr: u32) -> u32 {
    u32::midpoint(addr & 0x00ff_ffff, addr & 1)
}

/// True if the address may not be touched.
pub(crate) fn protected(addr: u32) -> bool {
    let bank = handle(addr) >> 8;
    !(0xA000_0000..0xA100_0000).contains(&addr)
        || matches!(bank, 0x1005 | 0x100e | 0x1033)
        || (0x1700..0x1800).contains(&bank)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_refused_span_is_protected() {
        let text = include_str!("../../../data/boards/refused_spans.json");
        let doc: serde_json::Value = serde_json::from_str(text).unwrap_or_default();
        let number = |v: &serde_json::Value| {
            v.as_str().and_then(|s| u32::from_str_radix(s.trim_start_matches("0x"), 16).ok()).unwrap_or(0)
        };
        let spans = doc.get("spans").and_then(serde_json::Value::as_array).cloned().unwrap_or_default();
        assert!(!spans.is_empty());
        for s in &spans {
            let (start, end) = (s.get("start").map_or(0, number), s.get("end").map_or(0, number));
            for h in start..end {
                assert!(protected(0xA000_0000 + 2 * h - (h & 1)), "{h:#x}");
            }
        }
        assert!(!protected(0xA000_5844));
    }
}
