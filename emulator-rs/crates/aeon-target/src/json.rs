//! Strict field access over `serde_json` values: unknown keys are errors, malformed values are errors.

use serde_json::{Map, Value};

use crate::TargetError;
use crate::known::{Known, Status, Tag};

pub(crate) type Obj = Map<String, Value>;

pub(crate) fn fail<T>(text: String) -> Result<T, TargetError> {
    Err(TargetError(text))
}

pub(crate) fn object<'a>(value: &'a Value, what: &str) -> Result<&'a Obj, TargetError> {
    value.as_object().map_or_else(|| fail(format!("{what}: not an object")), Ok)
}

/// Reject any key not in `allowed` (the schema has `additionalProperties: false`).
pub(crate) fn only_keys(obj: &Obj, allowed: &[&str], what: &str) -> Result<(), TargetError> {
    match obj.keys().find(|k| !allowed.contains(&k.as_str())) {
        Some(key) => fail(format!("{what}: unknown key `{key}`")),
        None => Ok(()),
    }
}

pub(crate) fn req_str(obj: &Obj, key: &str, what: &str) -> Result<String, TargetError> {
    match obj.get(key) {
        Some(Value::String(s)) => Ok(s.clone()),
        _ => fail(format!("{what}: missing string `{key}`")),
    }
}

pub(crate) fn opt_str(obj: &Obj, key: &str, what: &str) -> Result<Known<String>, TargetError> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(Known::Unknown),
        Some(Value::String(s)) => Ok(Known::Known(s.clone())),
        Some(_) => fail(format!("{what}: `{key}` is neither a string nor null")),
    }
}

pub(crate) fn opt_bool(obj: &Obj, key: &str, what: &str) -> Result<Known<bool>, TargetError> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(Known::Unknown),
        Some(Value::Bool(b)) => Ok(Known::Known(*b)),
        Some(_) => fail(format!("{what}: `{key}` is neither a boolean nor null")),
    }
}

/// An address or size: a non-negative integer or a `0x` string; null or missing is unknown.
pub(crate) fn opt_addr(obj: &Obj, key: &str, what: &str) -> Result<Known<u64>, TargetError> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(Known::Unknown),
        Some(v) => {
            addr_value(v).map(Known::Known).ok_or_else(|| TargetError(format!("{what}: bad address in `{key}`")))
        }
    }
}

pub(crate) fn addr_value(value: &Value) -> Option<u64> {
    match value {
        Value::Number(n) => n.as_u64(),
        Value::String(s) => {
            let digits = s.strip_prefix("0x")?;
            if digits.is_empty() || !digits.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            u64::from_str_radix(digits, 16).ok()
        }
        _ => None,
    }
}

pub(crate) fn opt_count(obj: &Obj, key: &str, what: &str) -> Result<Known<u64>, TargetError> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(Known::Unknown),
        Some(v) => v.as_u64().map(Known::Known).map_or_else(|| fail(format!("{what}: `{key}` is not a count")), Ok),
    }
}

pub(crate) fn str_list(obj: &Obj, key: &str, what: &str) -> Result<Known<Vec<String>>, TargetError> {
    match obj.get(key) {
        None | Some(Value::Null) => Ok(Known::Unknown),
        Some(Value::Array(items)) => items
            .iter()
            .map(|v| {
                v.as_str().map(str::to_owned).ok_or_else(|| TargetError(format!("{what}: `{key}` holds a non-string")))
            })
            .collect::<Result<Vec<_>, _>>()
            .map(Known::Known),
        Some(_) => fail(format!("{what}: `{key}` is neither a list nor null")),
    }
}

pub(crate) fn tag(obj: &Obj, what: &str) -> Result<Tag, TargetError> {
    match obj.get("tag") {
        None => Ok(Tag::U),
        Some(Value::String(s)) => match s.as_str() {
            "C" => Ok(Tag::C),
            "I" => Ok(Tag::I),
            "U" => Ok(Tag::U),
            other => fail(format!("{what}: bad tag `{other}`")),
        },
        Some(_) => fail(format!("{what}: bad tag")),
    }
}

pub(crate) fn status(obj: &Obj, what: &str) -> Result<Status, TargetError> {
    match obj.get("status").and_then(Value::as_str) {
        None | Some("unknown") => Ok(Status::Unknown),
        Some("measured") => Ok(Status::Measured),
        Some("inferred") => Ok(Status::Inferred),
        Some(other) => fail(format!("{what}: bad status `{other}`")),
    }
}

/// Ids are lowercase `[a-z0-9][a-z0-9.-]*` (also keeps path separators out of file names).
pub(crate) fn valid_id(id: &str) -> bool {
    let mut chars = id.chars();
    chars.next().is_some_and(|c| c.is_ascii_lowercase() || c.is_ascii_digit())
        && chars.all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '.' || c == '-')
}

pub(crate) fn req_id(obj: &Obj, key: &str, what: &str) -> Result<String, TargetError> {
    let id = req_str(obj, key, what)?;
    if valid_id(&id) { Ok(id) } else { fail(format!("{what}: `{key}` value `{id}` is not a valid id")) }
}
