//! Small helpers over `serde_json::Value` shared by the parsers (path-named errors, strict keys).

use crate::error::{Result, err};
use serde_json::{Map, Value};

/// The object at `path`, or an error.
pub(crate) fn object<'a>(v: &'a Value, path: &str) -> Result<&'a Map<String, Value>> {
    v.as_object().ok_or_else(|| err(path, "expected an object"))
}

/// Rejects every key outside `allowed` (and `notes`, which is free text).
pub(crate) fn only_keys(o: &Map<String, Value>, path: &str, allowed: &[&str]) -> Result<()> {
    match o.keys().find(|k| !allowed.contains(&k.as_str()) && *k != "notes") {
        Some(k) => Err(err(format!("{path}.{k}"), format!("unknown key (allowed: {})", allowed.join(", ")))),
        None => Ok(()),
    }
}

/// A required string.
pub(crate) fn string<'a>(o: &'a Map<String, Value>, key: &str, path: &str) -> Result<&'a str> {
    o.get(key).and_then(Value::as_str).ok_or_else(|| err(format!("{path}.{key}"), "expected a string"))
}

/// An optional bool (default when absent).
pub(crate) fn boolean(o: &Map<String, Value>, key: &str, path: &str, default: bool) -> Result<bool> {
    match o.get(key) {
        None => Ok(default),
        Some(v) => v.as_bool().ok_or_else(|| err(format!("{path}.{key}"), "expected true or false")),
    }
}

/// A required non-negative integer.
pub(crate) fn uint(o: &Map<String, Value>, key: &str, path: &str) -> Result<u64> {
    o.get(key).and_then(Value::as_u64).ok_or_else(|| err(format!("{path}.{key}"), "expected a non-negative integer"))
}

/// A lowercase `[a-z0-9_]` name.
pub(crate) fn check_name(name: &str, path: &str) -> Result<()> {
    let ok = !name.is_empty() && name.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'_');
    if ok { Ok(()) } else { Err(err(path, format!("{name:?} is not a name (lowercase letters, digits and _)"))) }
}

/// A number written as an integer, a decimal string or a `0x` string.
pub(crate) fn number_of(v: &Value) -> Option<u64> {
    match v {
        Value::Number(n) => n.as_u64(),
        Value::String(s) => {
            let t = s.trim().replace('_', "");
            match t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
                Some(h) => u64::from_str_radix(h, 16).ok(),
                None => t.parse().ok(),
            }
        }
        _ => None,
    }
}
