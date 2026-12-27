//! `emu insn-run --check`: compares one case's result with a recorded vendor-simulator result.
//!
//! Expectation columns (after the 7 input columns): `status  regs  F  CY  window  taken`.
//! * `status`: `ok`, `abort:<why>` (the simulator stopped on the case: not compared), or `gap` (nothing to run);
//! * `regs`: `n=hex n=hex` of the registers that differ from the input, `-` if none;
//! * `F`, `CY`: 0 or 1; `window`: 36 bytes of hex or `-` (not compared); `taken`: 0, 1 or `-` (a branch case).

use super::insn_run::Outcome;

/// A parsed expectation.
pub struct Expect {
    status: String,
    regs: String,
    f: String,
    cy: String,
    window: String,
    taken: String,
}

impl Expect {
    /// `None` when the columns are missing.
    pub fn parse(cols: &[String]) -> Option<Self> {
        let [status, regs, f, cy, window, taken] = cols.get(..6)? else { return None };
        Some(Self {
            status: status.clone(),
            regs: regs.clone(),
            f: f.clone(),
            cy: cy.clone(),
            window: window.clone(),
            taken: taken.clone(),
        })
    }

    /// True for a case that has no behaviour to run.
    pub fn is_gap(&self) -> bool {
        self.status == "gap"
    }

    /// `(agree | differ | sim_abort, detail)`.
    pub fn verdict(&self, o: &Outcome) -> (&'static str, String) {
        if self.status.starts_with("abort") {
            return ("sim_abort", format!("sim {} rust {} {}", self.status, o.status, o.changed_text()));
        }
        let mut why = Vec::new();
        let mut note = |name: &str, sim: &str, rust: &str| why.push(format!("{name} sim=[{sim}] rust=[{rust}]"));
        if o.status != "ok" {
            note("status", "ok", &o.status);
        }
        if o.changed_text() != self.regs {
            note("regs", &self.regs, &o.changed_text());
        }
        if o.f.to_string() != self.f {
            note("F", &self.f, &o.f.to_string());
        }
        if o.cy.to_string() != self.cy {
            note("CY", &self.cy, &o.cy.to_string());
        }
        if self.window != "-" && o.window != self.window {
            note("window", &self.window, &o.window);
        }
        let taken = if o.pc == o.end { "0" } else { "1" };
        if self.taken != "-" && taken != self.taken {
            note("taken", &self.taken, taken);
        }
        if why.is_empty() { ("agree", String::new()) } else { ("differ", why.join("; ")) }
    }
}
