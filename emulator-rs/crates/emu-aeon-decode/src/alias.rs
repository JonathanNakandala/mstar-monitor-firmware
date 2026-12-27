//! Mnemonic aliases. The decoder prints the vendor spelling of every mnemonic; the first Python decoder and early
//! versions of the Ghidra module printed other spellings. This table maps those to the vendor name, by name only: it
//! never changes what an encoding decodes to.
//!
//! An old name that is also a vendor name of another encoding (`bn.movhi`, `bn.sh`) is only valid as an old spelling, so
//! [`from_oracle`] must be applied to text from those tools only, never to decoder output.

/// `(old spelling, vendor name)`, sorted by the first column.
pub const ORACLE_TO_VENDOR: &[(&str, &str)] = &[
    ("bg.011i", "bg.chk_lu"),
    ("bg.addci_maybe", "bg.addic"),
    ("bg.b111", "bg.bnf"),
    ("bg.b111i", "bg.chk_ll"),
    ("bg.sbz", "bg.sb"),
    ("bg.sw_0", "bg.sw"),
    ("bg.sw_1", "bg.sh"),
    ("bn.cmov_0", "bn.cmov"),
    ("bn.cmovi", "bn.cmovii"),
    ("bn.cmovsi_2", "bn.cmovri"),
    ("bn.divs", "bn.div"),
    ("bn.movhi", "bn.msw"),
    ("bn.movhi_2", "bn.movhi"),
    ("bn.muls", "bn.mul"),
    ("bn.op0C", "bn.mlwz"),
    ("bn.op11_0", "bn.flb"),
    ("bn.op11_1", "bn.andn"),
    ("bn.op11_2", "bn.sub_s"),
    ("bn.op11_3", "bn.add_s"),
    ("bn.op17_10", "bn.swab"),
    ("bn.op17_12", "bn.bitrev"),
    ("bn.op17_16", "bn.count1"),
    ("bn.op17_18", "bn.entri"),
    ("bn.op17_1A", "bn.reti"),
    ("bn.op17_1C", "bn.rtnei"),
    ("bn.op17_7", "bn.cnreti"),
    ("bn.op17_C", "bn.fl1"),
    ("bn.op17_F", "bn.creti"),
    ("bn.sbz", "bn.sb"),
    ("bn.sh_1", "bn.sh"),
    ("bn.sh_2", "bn.sh"),
];

/// `(repo spelling, vendor name)` for encodings where the name we print differs from the vendor's. Empty: the decoder
/// already prints the vendor name everywhere a vendor name exists.
pub const REPO_TO_VENDOR: &[(&str, &str)] = &[];

/// The vendor name for a spelling printed by the older decoders; the input itself when it has no alias.
#[must_use]
pub fn from_oracle(name: &str) -> &str {
    ORACLE_TO_VENDOR.iter().find(|(from, _)| *from == name).map_or(name, |(_, to)| to)
}

/// The vendor name for a mnemonic as the decoder prints it (`--names vendor`).
#[must_use]
pub fn to_vendor(name: &str) -> &str {
    REPO_TO_VENDOR.iter().find(|(from, _)| *from == name).map_or(name, |(_, to)| to)
}

/// Rewrites the mnemonic (first word) of a printed instruction to the vendor name.
#[must_use]
pub fn vendor_text(text: &str) -> String {
    match text.split_once(' ') {
        Some((name, rest)) => format!("{} {rest}", to_vendor(name)),
        None => to_vendor(text).to_owned(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tables_are_sorted_and_aliases_map() {
        assert!(ORACLE_TO_VENDOR.windows(2).all(|w| w[0].0 < w[1].0));
        assert_eq!(from_oracle("bn.muls"), "bn.mul");
        assert_eq!(from_oracle("bn.add"), "bn.add");
        assert_eq!(vendor_text("bn.add r3,r4,r5"), "bn.add r3,r4,r5");
        assert_eq!(vendor_text(".word 0x5a"), ".word 0x5a");
    }
}
