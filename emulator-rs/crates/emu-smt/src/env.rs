//! Row inputs: symbolic (`TermEnv`, free variables named as in the files) and concrete (`ConcreteEnv`, `u32`).

use crate::print::{render, sort};
use crate::rows::{Env, Imm, Row, eval};
use crate::term::{Bit, Term};
use emu_aeon_exec::Quirks;
use std::collections::HashMap;
use std::fmt::Write;

/// Free variables: registers are `(_ BitVec 32)` named `rD`/`rA`/`rB`, flags are `(_ BitVec 1)` named `CY`/`F`/`OV`,
/// an immediate is a variable of its field width (`simm0_16` ...) extended inside the term.
pub struct TermEnv;

impl Env<Term> for TermEnv {
    fn reg(&self, name: &str) -> Term {
        Term::var(name, 32)
    }
    fn flag(&self, name: &str) -> Bit {
        Bit::var(name)
    }
    fn imm(&self, f: &Imm) -> Term {
        let v = Term::var(f.name, f.width);
        if f.signed { v.sext(32 - f.width) } else { v.zext(32 - f.width) }
    }
}

/// Concrete inputs by name: registers as values, flags as 0 or 1, immediates as the raw field bits.
#[derive(Default)]
pub struct ConcreteEnv(pub HashMap<String, u32>);

impl Env<u32> for ConcreteEnv {
    fn reg(&self, name: &str) -> u32 {
        self.0.get(name).copied().unwrap_or(0)
    }
    fn flag(&self, name: &str) -> bool {
        self.0.get(name).copied().unwrap_or(0) & 1 != 0
    }
    fn imm(&self, f: &Imm) -> u32 {
        let raw = self.0.get(f.name).copied().unwrap_or(0) & ((1u32 << f.width) - 1);
        let shift = 32 - f.width;
        if f.signed { (((raw << shift) as i32) >> shift) as u32 } else { raw }
    }
}

/// The input variables of a row as `(name, width)`, sorted by name (ASCII, as declares them).
#[must_use]
pub fn inputs(row: &Row) -> Vec<(String, u32)> {
    let mut v: Vec<(String, u32)> = row.regs.iter().map(|n| ((*n).to_string(), 32)).collect();
    v.extend(row.flags.iter().map(|n| ((*n).to_string(), 1)));
    v.extend(row.imm.map(|i| (i.name.to_string(), i.width)));
    v.sort();
    v
}

/// The `rust_out_*` terms of a row as `(name, term id)`: `rD`, `CY`, `OV`, `F`, `MULH` (the multiply high SPR, which
/// Earlier work has no term for).
#[must_use]
pub fn outputs(row: &Row, q: &Quirks) -> Vec<(String, u32)> {
    let Some(o) = eval::<Term, _>(row, &TermEnv, q) else { return vec![] };
    let mut v = Vec::new();
    let mut put = |n: &str, id: u32| v.push((format!("rust_out_{n}"), id));
    if let Some(t) = o.rd {
        put("rD", t.id());
    }
    for (n, b) in [("CY", o.cy), ("OV", o.ov), ("F", o.f)] {
        if let Some(b) = b {
            put(n, b.term().id());
        }
    }
    if let Some(t) = o.mul_high {
        put("MULH", t.id());
    }
    v
}

/// One `.rust.smt2` fragment: set-logic, the input declarations (the names and widths), the `rust_out_*`
/// definitions and, for division, `rust_pre`. Sub-terms used twice are named `rt<n>`.
#[must_use]
pub fn emit(row: &Row, q: &Quirks) -> String {
    let mut s = String::new();
    let _ = writeln!(s, "; row {} (Rust side: emu-smt Term over the pure core of emu-aeon-exec)", row.name);
    let _ = writeln!(s, "; quirks: mul_sets_high={}", q.mul_sets_high);
    s.push_str("; inputs use plain names; outputs are rust_out_<rD|CY|OV|F|MULH>; shared names are rt<n>\n");
    s.push_str("(set-logic QF_BV)\n");
    for (n, w) in inputs(row) {
        let _ = writeln!(s, "(declare-const {n} {})", sort(w));
    }
    s.push_str(&render(&outputs(row, q), "rt"));
    if row.has_pre() {
        s.push_str("; the executor's guard in exec(): a zero divisor stops with Stuck before alu is called\n");
        s.push_str("(define-fun rust_pre () Bool (distinct rB #x00000000))\n");
    }
    s
}
