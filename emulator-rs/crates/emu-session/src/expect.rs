//! `expect`: an assertion about the machine as it stands, as an op (phase 3). The answer is `ok: true` whether it holds or not;
//! `result.pass` says which, with the expected and actual values and the name and message the scenario gave. An error line
//! means the expectation itself was malformed. `emu test` (`scenario.rs`) sends these lines and adds the two kinds that need
//! the last response or a saved value (`result` and `var`), which use the same comparison ([`compare`]).
//!
//! Kinds: `ui`, `focus`, `page`, `key`, `icount`, `tick` (numbers of the record), `menu` (its name), `record` (any of `ui`,
//! `page`, `focus`, `key`, `menu`, `digest` given as fields, all must hold), `memory` (`address`, `size` 1, 2 or 4, `mask`; RAM only, the
//! rule of `mem`), `digest` (the picture of the OSD log now: `equals` a hex string), `no_halt` and `halted`.
//! Comparisons: `equals`, `not_equals`, `within` (with `equals`: a tolerance), `within_pct` (with `equals`), `at_most`,
//! `at_least`; all that are given must hold. Numbers are JSON numbers or `"0x.."` strings.

use crate::loaded::Loaded;
use crate::policy::check_read;
use crate::proto::{Args, Failure, Reply};
use serde_json::{Map, Value, json};

/// The fields an `expect` request takes.
pub const FIELDS: [&str; 18] = [
    "kind",
    "name",
    "message",
    "equals",
    "not_equals",
    "within",
    "within_pct",
    "at_most",
    "at_least",
    "address",
    "size",
    "mask",
    "ui",
    "page",
    "focus",
    "key",
    "menu",
    "digest",
];

/// A number from a JSON number or a `"0x.."` or decimal string.
#[must_use]
pub fn as_num(v: &Value) -> Option<f64> {
    match v {
        Value::Number(n) => n.as_f64(),
        Value::String(s) => {
            s.strip_prefix("0x").map_or_else(|| s.parse().ok(), |h| u32::from_str_radix(h, 16).ok().map(f64::from))
        }
        _ => None,
    }
}

fn same(a: &Value, b: &Value) -> bool {
    match (as_num(a), as_num(b)) {
        (Some(x), Some(y)) if !(a.is_string() && b.is_string()) => (x - y).abs() < f64::EPSILON,
        _ => a == b,
    }
}

/// Compares `actual` with the comparisons in `spec`; whether all hold, and a text of what was expected.
///
/// # Errors
/// `bad_request` for a comparison that needs a number and was not given one, or none given at all.
pub fn compare(actual: &Value, spec: &Map<String, Value>) -> Result<(bool, String), Failure> {
    let num = |k: &str| -> Result<Option<f64>, Failure> {
        spec.get(k).map(|v| as_num(v).ok_or_else(|| Failure::bad(format!("{k}: expected a number")))).transpose()
    };
    let (mut ok, mut said) = (true, Vec::new());
    let mut any = false;
    if let Some(e) = spec.get("equals") {
        any = true;
        let tol = match (num("within")?, num("within_pct")?, as_num(e)) {
            (Some(t), _, Some(_)) => Some(t),
            (None, Some(p), Some(x)) => Some(x.abs() * p / 100.0),
            _ => None,
        };
        let holds = match (tol, as_num(actual), as_num(e)) {
            (Some(t), Some(a), Some(x)) => (a - x).abs() <= t,
            _ => same(actual, e),
        };
        ok &= holds;
        said.push(tol.map_or_else(|| format!("equals {e}"), |t| format!("equals {e} within {t}")));
    }
    if let Some(n) = spec.get("not_equals") {
        any = true;
        ok &= !same(actual, n);
        said.push(format!("not equals {n}"));
    }
    for (key, le) in [("at_most", true), ("at_least", false)] {
        if let Some(limit) = num(key)? {
            any = true;
            let a = as_num(actual);
            ok &= a.is_some_and(|a| if le { a <= limit } else { a >= limit });
            said.push(format!("{} {limit}", if le { "at most" } else { "at least" }));
        }
    }
    if any {
        Ok((ok, said.join(", ")))
    } else {
        Err(Failure::bad("expect: give equals, not_equals, at_most or at_least"))
    }
}

impl Loaded {
    /// The digest of the OSD picture now (see `osd`), without writing a file.
    pub(crate) fn digest_now(&mut self) -> Result<String, Failure> {
        let rec = self.record()?;
        let (flash, lang) = (&self.flash, self.lang);
        let Some(c) = self.capture.as_mut() else {
            return Err(Failure::new("unsupported", "the board has no OSD map (or load had osd off)"));
        };
        Ok(c.picture(flash, (rec.tick, rec.ui, rec.focus), lang, None)?.digest)
    }

    fn actual(&mut self, kind: &str, a: &Args) -> Result<Value, Failure> {
        let rec = self.record()?;
        Ok(match kind {
            "ui" => json!(rec.ui),
            "focus" => json!(rec.focus),
            "page" => json!(rec.page),
            "key" => json!(rec.key),
            "icount" => json!(rec.icount),
            "tick" => json!(rec.tick),
            "menu" => json!(rec.menu),
            "digest" => json!(self.digest_now()?),
            "no_halt" | "halted" => json!(self.halted),
            "memory" => {
                let (address, size) = (a.u32("address")?, a.opt_u32("size")?.unwrap_or(4));
                let size = usize::try_from(size).ok().filter(|s| matches!(s, 1 | 2 | 4));
                let size = size.ok_or_else(|| Failure::bad("memory: size is 1, 2 or 4"))?;
                check_read(address, size, self.m.xip())?;
                let b = self.m.read_memory(address, size).map_err(|e| Failure::new("emulator", e.to_string()))?;
                let v = b.iter().rev().fold(0u32, |v, x| v << 8 | u32::from(*x));
                json!(v & a.opt_u32("mask")?.unwrap_or(u32::MAX))
            }
            "record" => json!({"ui": rec.ui, "page": rec.page, "focus": rec.focus, "key": rec.key, "menu": rec.menu}),
            o => return Err(Failure::bad(format!("expect kind {o:?} is not one this op evaluates"))),
        })
    }

    /// `expect`: see the module text.
    pub fn expect(&mut self, a: &Args) -> Reply {
        let kind = a.str("kind")?;
        let mut actual = self.actual(kind, a)?;
        let spec: Map<String, Value> = ["equals", "not_equals", "within", "within_pct", "at_most", "at_least"]
            .iter()
            .filter_map(|k| a.opt_value(k).map(|v| ((*k).to_owned(), v.clone())))
            .collect();
        let (pass, expected) = match kind {
            "no_halt" => (actual.is_null(), "the machine has not stopped".to_owned()),
            "halted" => (!actual.is_null(), "the machine has stopped".to_owned()),
            "record" => {
                let mut want = Vec::new();
                let mut pass = true;
                for k in ["ui", "page", "focus", "key", "menu"] {
                    if let Some(v) = a.opt_value(k) {
                        pass &= actual.get(k).is_some_and(|x| same(x, v));
                        want.push(format!("{k} {v}"));
                    }
                }
                if let Some(d) = a.opt_value("digest") {
                    let got = self.digest_now()?;
                    pass &= d.as_str() == Some(got.as_str());
                    want.push(format!("digest {d}"));
                    if let Some(o) = actual.as_object_mut() {
                        o.insert("digest".into(), json!(got));
                    }
                }
                if want.is_empty() {
                    return Err(Failure::bad("record: give at least one of ui, page, focus, key, menu"));
                }
                (pass, want.join(", "))
            }
            _ => compare(&actual, &spec)?,
        };
        let message = a.opt_str("message")?.unwrap_or("");
        Ok(
            json!({"kind": kind, "name": a.opt_str("name")?, "pass": pass, "expected": expected, "actual": actual, "message": message}),
        )
    }
}
