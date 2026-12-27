//! The subject of a function's evidence: code we built, or the vendor's own (stock) bytes. The subject decides which
//! record stands for rungs 4 and 7 and which `n/a` is accepted.

/// The only reason a stock function may carry `n/a`, and only on rung 5: the stock bytes are what rung 5 compares to.
pub const STOCK_ANCHOR: &str = "stock-is-the-anchor";

/// What the evidence of a function is about.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Subject {
    /// Code compiled or assembled by our toolchain (the default).
    #[default]
    Built,
    /// The vendor's own bytes: no compile step.
    Stock,
}

impl Subject {
    /// Parse the schema value.
    #[must_use]
    pub fn parse(text: &str) -> Option<Self> {
        match text {
            "built" => Some(Self::Built),
            "stock" => Some(Self::Stock),
            _ => None,
        }
    }

    /// The schema name.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Built => "built",
            Self::Stock => "stock",
        }
    }

    /// The evidence slot that stands for rung `n`: a stock function's rung 4 is `4S` and its rung 7 is `7S`; everything
    /// else is the rung number. The second value is the variant to print in the record.
    #[must_use]
    pub fn slot(self, n: usize) -> (String, Option<&'static str>) {
        match (self, n) {
            (Self::Stock, 4) => ("4S".to_owned(), Some("4S")),
            (Self::Stock, 7) => ("7S".to_owned(), Some("7S")),
            _ => (n.to_string(), None),
        }
    }

    /// Whether an evidence `n/a` with `reason` is accepted on rung `n`. Rungs 4, 5 and 7 have no `n/a` for built code
    /// (the ladder reads it as `missing`); for stock code only rung 5 with the anchor reason. Other rungs are unchanged.
    #[must_use]
    pub fn accepts_n_a(self, n: usize, reason: &str) -> bool {
        match (self, n) {
            (_, 4 | 7) | (Self::Built, 5) => false,
            (Self::Stock, 5) => reason == STOCK_ANCHOR,
            _ => true,
        }
    }
}

/// A recorded 7S pass must say how many calls it observed: at least one, and no call with a violation.
#[must_use]
pub fn observed_cleanly(counts: Option<&serde_json::Value>) -> bool {
    let get = |k: &str| counts.and_then(|c| c.get(k)).and_then(serde_json::Value::as_u64);
    matches!((get("pass"), get("total")), (Some(p), Some(t)) if t > 0 && p == t)
}
