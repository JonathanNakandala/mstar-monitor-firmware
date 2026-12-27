//! The bank name table: which register banks have a documented block name, and how sure that name is.

/// One named bank range.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BankName {
    /// First bank (inclusive).
    pub lo: u32,
    /// Last bank (inclusive).
    pub hi: u32,
    /// Block name.
    pub name: String,
    /// `C`, `I` or `U`.
    pub tag: String,
    /// Where the name comes from.
    pub source: String,
}

/// The repository's table, `data/banks/bank_names.tsv`, built in.
#[must_use]
pub fn builtin() -> Vec<BankName> {
    parse_table(include_str!("../../../data/banks/bank_names.tsv"))
}

/// Parse the table: tab-separated `lo hi name tag source`, `#` lines and the header row are skipped.
#[must_use]
pub fn parse_table(text: &str) -> Vec<BankName> {
    let mut out = Vec::new();
    for line in text.lines().filter(|l| !l.starts_with('#') && !l.trim().is_empty()) {
        let mut f = line.split('\t');
        let (Some(lo), Some(hi), Some(name), Some(tag), Some(source)) =
            (f.next(), f.next(), f.next(), f.next(), f.next())
        else {
            continue;
        };
        let parse = |s: &str| u32::from_str_radix(s.trim_start_matches("0x"), 16).ok();
        if let (Some(lo), Some(hi)) = (parse(lo), parse(hi)) {
            out.push(BankName { lo, hi, name: name.into(), tag: tag.into(), source: source.into() });
        }
    }
    out
}

/// The most specific (narrowest) entry that covers `bank`, or `None` (an unnamed bank is `[U]`).
#[must_use]
pub fn lookup(table: &[BankName], bank: u32) -> Option<&BankName> {
    table.iter().filter(|e| e.lo <= bank && bank <= e.hi).min_by_key(|e| e.hi - e.lo)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn narrowest_range_wins_and_header_is_skipped() {
        let t = parse_table("lo\thi\tname\ttag\tsource\n0x1130\t0x113f\tpanel\tI\tx\n0x1130\t0x1131\ttx0\tC\ty\n");
        assert_eq!(t.len(), 2, "the header row has no hex numbers and is dropped");
        assert_eq!(lookup(&t, 0x1130).map(|e| e.name.as_str()), Some("tx0"));
        assert_eq!(lookup(&t, 0x1135).map(|e| e.name.as_str()), Some("panel"));
        assert!(lookup(&t, 0x2000).is_none());
    }
}
