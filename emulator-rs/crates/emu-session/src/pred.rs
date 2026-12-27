//! The predicates of `run_until`: a value (a state byte of the record, or 1, 2 or 4 bytes of RAM) that equals, differs from or
//! changed from what it was when the call began; a pc reached; the machine stopping. Each is a JSON object with a `kind`.
//!
//! * `{"kind":"ui"|"focus"|"page"|"key", "equals":N | "not_equals":N | "changed":true}`
//! * `{"kind":"mem", "address":A, "size":1|2|4, "mask":M, "equals":N | "not_equals":N | "changed":true}` (RAM only, the policy of `mem`)
//! * `{"kind":"pc", "address":A}`: the pc is A at the top of a pass (blocks are split at the address, so it is exact)
//! * `{"kind":"halt"}`: an emulator stop ends the call with `reason: "halt"` instead of an error line

use crate::policy::check_read;
use crate::proto::{Args, Failure};
use emu_keys::Record;
use emu_machine::Machine;
use serde_json::{Map, Value};

/// The most predicates one call takes.
pub const MAX_PREDS: usize = 16;

/// How a sampled value is tested.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Test {
    /// Equal to.
    Eq(u32),
    /// Not equal to.
    Ne(u32),
    /// Different from the value at the start of the call.
    Changed,
}

/// What is sampled.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Source {
    /// UI state byte of the record.
    Ui,
    /// Focus window of the record.
    Focus,
    /// Page variable of the record.
    Page,
    /// The key byte.
    Key,
    /// RAM: address, size, mask.
    Mem(u32, u8, u32),
}

/// One predicate.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Pred {
    /// A sampled value and its test.
    Value(Source, Test),
    /// The pc reaches the address.
    Pc(u32),
    /// An emulator stop is an ordinary end.
    Halt,
}

fn number(o: &Map<String, Value>, key: &str) -> Result<Option<u32>, Failure> {
    let Some(v) = o.get(key) else { return Ok(None) };
    let n = match v {
        Value::Number(n) => n.as_u64(),
        Value::String(s) => s.strip_prefix("0x").map_or_else(|| s.parse().ok(), |h| u64::from_str_radix(h, 16).ok()),
        _ => None,
    };
    n.and_then(|n| u32::try_from(n).ok())
        .map(Some)
        .ok_or_else(|| Failure::bad(format!("{key}: expected a 32-bit number (integer or \"0x..\" string)")))
}

impl Pred {
    /// Parses one predicate object (`xip`: the flash view is still on, so low memory is not RAM).
    ///
    /// # Errors
    /// `bad_request` for a malformed one, `refused` for memory a read would refuse.
    pub fn parse(v: &Value, xip: bool) -> Result<Self, Failure> {
        let o = v.as_object().ok_or_else(|| Failure::bad("a predicate is an object with a kind"))?;
        let kind = o.get("kind").and_then(Value::as_str).ok_or_else(|| Failure::bad("predicate: kind is required"))?;
        let allowed: &[&str] = match kind {
            "ui" | "focus" | "page" | "key" => &["kind", "equals", "not_equals", "changed"],
            "mem" => &["kind", "address", "size", "mask", "equals", "not_equals", "changed"],
            "pc" => &["kind", "address"],
            "halt" => &["kind"],
            o => {
                return Err(Failure::bad(format!("predicate kind {o:?} is not ui, focus, page, key, mem, pc or halt")));
            }
        };
        if let Some(k) = o.keys().find(|k| !allowed.contains(&k.as_str())) {
            return Err(Failure::bad(format!("predicate {kind}: unknown field {k:?}")));
        }
        let source = match kind {
            "ui" => Source::Ui,
            "focus" => Source::Focus,
            "page" => Source::Page,
            "key" => Source::Key,
            "pc" => return Ok(Self::Pc(number(o, "address")?.ok_or_else(|| Failure::bad("pc: address is required"))?)),
            "halt" => return Ok(Self::Halt),
            _ => {
                let address = number(o, "address")?.ok_or_else(|| Failure::bad("mem: address is required"))?;
                let size = number(o, "size")?.unwrap_or(4);
                let size = u8::try_from(size).ok().filter(|s| matches!(s, 1 | 2 | 4));
                let size = size.ok_or_else(|| Failure::bad("mem: size is 1, 2 or 4"))?;
                check_read(address, usize::from(size), xip)?;
                Source::Mem(address, size, number(o, "mask")?.unwrap_or(u32::MAX))
            }
        };
        let test = match (number(o, "equals")?, number(o, "not_equals")?, o.get("changed")) {
            (Some(n), None, None) => Test::Eq(n),
            (None, Some(n), None) => Test::Ne(n),
            (None, None, Some(Value::Bool(true))) => Test::Changed,
            _ => return Err(Failure::bad(format!("{kind}: exactly one of equals, not_equals or \"changed\": true"))),
        };
        Ok(Self::Value(source, test))
    }

    /// The value a `Value` predicate looks at now (`None`: the record has no such field or the read failed).
    #[must_use]
    pub fn sample(&self, m: &Machine, rec: &Record) -> Option<u32> {
        let Self::Value(src, _) = self else { return None };
        match *src {
            Source::Ui => rec.ui,
            Source::Focus => rec.focus,
            Source::Page => rec.page,
            Source::Key => Some(rec.key),
            Source::Mem(a, n, mask) => {
                let b = m.read_memory(a, usize::from(n)).ok()?;
                Some(b.iter().rev().fold(0u32, |v, x| v << 8 | u32::from(*x)) & mask)
            }
        }
    }

    /// Whether a `Value` predicate holds for `now`, given the sample at the start of the call.
    #[must_use]
    pub fn holds(&self, now: Option<u32>, start: Option<u32>) -> bool {
        match self {
            Self::Value(_, Test::Eq(n)) => now == Some(*n),
            Self::Value(_, Test::Ne(n)) => now.is_some_and(|v| v != *n),
            Self::Value(_, Test::Changed) => now != start,
            _ => false,
        }
    }

    /// True for the kinds that read the record.
    #[must_use]
    pub fn needs_record(&self) -> bool {
        matches!(self, Self::Value(Source::Ui | Source::Focus | Source::Page | Source::Key, _))
    }
}

/// The `until` list of a request (absent: none).
///
/// # Errors
/// As [`Pred::parse`]; more than [`MAX_PREDS`].
pub fn parse_list(a: &Args, xip: bool) -> Result<Vec<Pred>, Failure> {
    let Some(v) = a.opt_value("until") else { return Ok(Vec::new()) };
    let list = v.as_array().ok_or_else(|| Failure::bad("until: an array of predicates"))?;
    if list.len() > MAX_PREDS {
        return Err(Failure::bad(format!("until: at most {MAX_PREDS} predicates")));
    }
    list.iter().map(|p| Pred::parse(p, xip)).collect()
}
