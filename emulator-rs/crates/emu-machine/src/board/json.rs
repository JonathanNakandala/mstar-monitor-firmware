//! Typed access to the profile JSON with the path of the field in every error.

use super::Status;
use serde_json::{Map, Value};

pub(crate) type Obj = Map<String, Value>;
pub(crate) type Res<T> = Result<T, String>;

pub(crate) fn obj<'a>(v: &'a Value, path: &str) -> Res<&'a Obj> {
    v.as_object().ok_or_else(|| format!("{path}: expected an object"))
}

/// Refuses keys outside `allowed` (plus `notes` and `evidence`, free text everywhere): a typo is an error.
pub(crate) fn only(o: &Obj, path: &str, allowed: &[&str]) -> Res<()> {
    for k in o.keys() {
        if !allowed.contains(&k.as_str()) && k != "notes" && k != "evidence" {
            return Err(format!("{path}: unknown key {k:?}"));
        }
    }
    Ok(())
}

pub(crate) fn req<'a>(o: &'a Obj, key: &str, path: &str) -> Res<&'a Value> {
    o.get(key).ok_or_else(|| format!("{path}: missing {key:?}"))
}

pub(crate) fn text(o: &Obj, key: &str, path: &str) -> Res<String> {
    req(o, key, path)?.as_str().map(str::to_owned).ok_or_else(|| format!("{path}.{key}: expected a string"))
}

pub(crate) fn opt_text(o: &Obj, key: &str, path: &str) -> Res<Option<String>> {
    match o.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => v.as_str().map(|s| Some(s.to_owned())).ok_or_else(|| format!("{path}.{key}: expected a string")),
    }
}

/// A 32-bit number: a JSON integer, a decimal string or a `0x` hexadecimal string.
pub(crate) fn num(v: &Value, path: &str) -> Res<u32> {
    let bad = || format!("{path}: expected a 32-bit number (integer or \"0x...\" string), got {v}");
    match v {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()).ok_or_else(bad),
        Value::String(s) => {
            let t = s.trim().replace('_', "");
            let parsed = match t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
                Some(h) => u32::from_str_radix(h, 16),
                None => t.parse(),
            };
            parsed.map_err(|_| bad())
        }
        _ => Err(bad()),
    }
}

pub(crate) fn req_num(o: &Obj, key: &str, path: &str) -> Res<u32> {
    num(req(o, key, path)?, &format!("{path}.{key}"))
}

/// A number that may be absent or null (the board has no such address).
pub(crate) fn opt_num(o: &Obj, key: &str, path: &str) -> Res<Option<u32>> {
    match o.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(v) => num(v, &format!("{path}.{key}")).map(Some),
    }
}

pub(crate) fn status(o: &Obj, path: &str) -> Res<Status> {
    match req(o, "status", path)?.as_str() {
        Some("measured") => Ok(Status::Measured),
        Some("learned") => Ok(Status::Learned),
        Some("proposed") => Ok(Status::Proposed),
        Some("guess") => Ok(Status::Guess),
        _ => Err(format!("{path}.status: expected \"measured\", \"learned\", \"proposed\" or \"guess\"")),
    }
}

pub(crate) fn array<'a>(o: &'a Obj, key: &str, path: &str) -> Res<&'a Vec<Value>> {
    req(o, key, path)?.as_array().ok_or_else(|| format!("{path}.{key}: expected an array"))
}

pub(crate) fn hex_bytes(s: &str, path: &str) -> Res<Vec<u8>> {
    if s.is_empty() || !s.len().is_multiple_of(2) || !s.is_ascii() {
        return Err(format!("{path}: expected an even number of hex digits"));
    }
    (0..s.len() / 2)
        .map(|i| s.get(2 * i..2 * i + 2).and_then(|h| u8::from_str_radix(h, 16).ok()))
        .collect::<Option<Vec<u8>>>()
        .ok_or_else(|| format!("{path}: not hexadecimal"))
}
