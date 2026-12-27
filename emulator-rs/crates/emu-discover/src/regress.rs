//! Regression against a known table: how many of the proposed rows exist in the real one, which real rows the run never
//! reached, which proposals are not in the real table.

use crate::hooks::Candidate;
use crate::model::Proposal;
use emu_bus::{Kind, StrictTable};

/// Counts and lists of a comparison.
#[derive(Debug, Default)]
pub struct Comparison {
    /// Rows of the real table with read access.
    pub real_read_rows: usize,
    /// Read rows the run proposed that the real table has with read access.
    pub found: Vec<u32>,
    /// Proposed read rows the real table lacks (or has without read access).
    pub extra: Vec<u32>,
    /// Real read rows the run did not propose (not reached in the budget, or never read).
    pub missed: Vec<u32>,
    /// Proposed rows whose write flag differs from the real row's.
    pub access_differs: Vec<u32>,
}

impl Comparison {
    /// Share of proposed read rows that are real rows.
    #[must_use]
    pub fn precision(&self) -> f64 {
        let n = self.found.len() + self.extra.len();
        if n == 0 { 1.0 } else { self.found.len() as f64 / n as f64 }
    }

    /// Share of the real read rows that were proposed.
    #[must_use]
    pub fn recall(&self) -> f64 {
        if self.real_read_rows == 0 { 1.0 } else { self.found.len() as f64 / self.real_read_rows as f64 }
    }
}

/// Compares the proposed read rows with `real`.
#[must_use]
pub fn compare_rows(proposals: &[Proposal], real: &StrictTable) -> Comparison {
    let mut c = Comparison::default();
    let proposed: Vec<&Proposal> = proposals.iter().filter(|p| p.access.contains('r')).collect();
    for p in &proposed {
        match real.get(p.address).filter(|e| e.access.allows(Kind::Read)) {
            Some(e) => {
                c.found.push(p.address);
                if e.access.allows(Kind::Write) != p.access.contains('w') {
                    c.access_differs.push(p.address);
                }
            }
            None => c.extra.push(p.address),
        }
    }
    for a in real.addresses() {
        if real.get(a).is_some_and(|e| e.access.allows(Kind::Read)) {
            c.real_read_rows += 1;
            if !proposed.iter().any(|p| p.address == a) {
                c.missed.push(a);
            }
        }
    }
    c
}

/// For each `(hook, address)` of a profile, whether a candidate with that hook and address exists.
#[must_use]
pub fn compare_hooks(candidates: &[Candidate], known: &[(&'static str, u32)]) -> Vec<(&'static str, u32, bool)> {
    known.iter().map(|(h, a)| (*h, *a, candidates.iter().any(|c| c.hook == *h && c.address == *a))).collect()
}
