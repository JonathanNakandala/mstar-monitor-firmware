//! The result of every rule. A rule that could not decide is `NotChecked`, never `Pass`.

use std::collections::{BTreeMap, BTreeSet};

/// Every rule, in the order printed. A rule without findings and without a reason passes.
pub(crate) const RULES: [&str; 13] = [
    "declared",
    "inbound",
    "decode",
    "allowed",
    "branches",
    "intent",
    "writes",
    "spr",
    "stack",
    "abi",
    "irq-registers",
    "drive",
    "flash",
];

/// The state of one rule.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Status {
    /// No finding.
    Pass,
    /// At least one finding.
    Fail,
    /// The rule could not be applied.
    NotChecked,
}

impl Status {
    /// The printed form.
    #[must_use]
    pub const fn text(self) -> &'static str {
        match self {
            Self::Pass => "PASS",
            Self::Fail => "FAIL",
            Self::NotChecked => "NOT CHECKED",
        }
    }
}

/// Findings per rule, reasons a rule is unchecked, and facts worth reading.
#[derive(Debug, Default)]
pub struct Report {
    findings: BTreeMap<&'static str, BTreeSet<String>>,
    unchecked: BTreeMap<&'static str, String>,
    notes: BTreeSet<String>,
    accepted: BTreeSet<String>,
}

impl Report {
    pub(crate) fn new() -> Self {
        Self::default()
    }

    pub(crate) fn fail(&mut self, rule: &'static str, what: String) {
        self.findings.entry(rule).or_default().insert(what);
    }

    pub(crate) fn unchecked(&mut self, rule: &'static str, why: String) {
        self.unchecked.insert(rule, why);
    }

    pub(crate) fn note(&mut self, what: String) {
        self.notes.insert(what);
    }

    /// Something no rule could follow that a declaration vouches for. It is listed, so that a pass is never silent
    /// about it.
    pub(crate) fn accept(&mut self, what: String) {
        self.accepted.insert(what);
    }

    /// The declared places that were accepted without being followed.
    #[must_use]
    pub fn accepted(&self) -> Vec<&str> {
        self.accepted.iter().map(String::as_str).collect()
    }

    /// The state of `rule`: a finding wins over "not checked".
    #[must_use]
    pub fn status(&self, rule: &str) -> Status {
        if self.findings.contains_key(rule) {
            Status::Fail
        } else if self.unchecked.contains_key(rule) {
            Status::NotChecked
        } else {
            Status::Pass
        }
    }

    /// Fail if any rule failed, else not checked if any rule was not, else pass.
    #[must_use]
    pub fn verdict(&self) -> Status {
        let all = RULES.map(|r| self.status(r));
        if all.contains(&Status::Fail) {
            Status::Fail
        } else if all.contains(&Status::NotChecked) {
            Status::NotChecked
        } else {
            Status::Pass
        }
    }

    /// Machine-readable form.
    #[must_use]
    pub fn json(&self) -> serde_json::Value {
        let rules: serde_json::Map<String, serde_json::Value> = RULES
            .iter()
            .map(|r| {
                let row = serde_json::json!({
                    "status": self.status(r).text(),
                    "findings": self.findings.get(r),
                    "why_not_checked": self.unchecked.get(r),
                });
                ((*r).to_owned(), row)
            })
            .collect();
        serde_json::json!({
            "schema": "binlint/1", "verdict": self.verdict().text(), "rules": rules, "notes": self.notes,
            "accepted": self.accepted,
        })
    }
}
