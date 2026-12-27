//! The wire: one JSON object per line in, one per line out. Requests are `{"op": NAME, "id": ANY, ...fields}`; unknown
//! fields are errors. Responses are `{"schema": "emu.serve/2", "id": ..., "op": NAME, "ok": true, "result": {...}}` or
//! `{..., "ok": false, "error": {"code": CODE, "message": TEXT}}`. Nothing in a response depends on wall time, the
//! environment or the boot cache, so the same requests give the same lines.

use serde_json::{Map, Value, json};

/// The schema word of every response.
pub const SCHEMA: &str = "emu.serve/2";
/// The schema of phase 1, which every op of it still follows.
pub const COMPATIBLE: &str = "emu.serve/1";

/// Why a request failed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Failure {
    /// `bad_request`, `no_machine`, `refused`, `unsupported`, `emulator`, `halted`, `guard` (a `write_mem` whose expected old
    /// bytes differ: nothing was written), `io` or `internal`.
    pub code: &'static str,
    /// What is wrong.
    pub message: String,
}

impl Failure {
    /// A failure.
    pub fn new(code: &'static str, message: impl Into<String>) -> Self {
        Self { code, message: message.into() }
    }

    /// A malformed or unknown request.
    pub fn bad(message: impl Into<String>) -> Self {
        Self::new("bad_request", message)
    }
}

impl From<crate::policy::Refusal> for Failure {
    fn from(r: crate::policy::Refusal) -> Self {
        Self::new("refused", r.0)
    }
}

/// What a handler returns.
pub type Reply = Result<Value, Failure>;

/// The fields of one request, checked against the names the op accepts.
pub struct Args<'a> {
    map: &'a Map<String, Value>,
}

impl<'a> Args<'a> {
    /// Takes the object; a field outside `allowed` (and `op`, `id`) is an error.
    ///
    /// # Errors
    /// The unknown field.
    pub fn new(map: &'a Map<String, Value>, allowed: &[&str]) -> Result<Self, Failure> {
        for k in map.keys() {
            if k != "op" && k != "id" && !allowed.contains(&k.as_str()) {
                return Err(Failure::bad(format!("unknown field {k:?} (this op takes: {})", allowed.join(", "))));
            }
        }
        Ok(Self { map })
    }

    fn get(&self, key: &str) -> Option<&'a Value> {
        self.map.get(key).filter(|v| !v.is_null())
    }

    /// A required string.
    ///
    /// # Errors
    /// Missing or not a string.
    pub fn str(&self, key: &str) -> Result<&'a str, Failure> {
        self.opt_str(key)?.ok_or_else(|| Failure::bad(format!("{key}: required")))
    }

    /// An optional string.
    ///
    /// # Errors
    /// Present and not a string.
    pub fn opt_str(&self, key: &str) -> Result<Option<&'a str>, Failure> {
        self.get(key).map(|v| v.as_str().ok_or_else(|| Failure::bad(format!("{key}: expected a string")))).transpose()
    }

    /// An optional number: JSON integer or a `0x` hexadecimal string.
    ///
    /// # Errors
    /// Present and not a 32-bit number.
    pub fn opt_u32(&self, key: &str) -> Result<Option<u32>, Failure> {
        let Some(v) = self.get(key) else { return Ok(None) };
        let n = match v {
            Value::Number(n) => n.as_u64(),
            Value::String(s) => s
                .strip_prefix("0x")
                .map_or_else(|| s.parse::<u64>().ok(), |h| u64::from_str_radix(&h.replace('_', ""), 16).ok()),
            _ => None,
        };
        n.and_then(|n| u32::try_from(n).ok())
            .map(Some)
            .ok_or_else(|| Failure::bad(format!("{key}: expected a 32-bit number (integer or \"0x..\" string)")))
    }

    /// A required number.
    ///
    /// # Errors
    /// Missing or not a 32-bit number.
    pub fn u32(&self, key: &str) -> Result<u32, Failure> {
        self.opt_u32(key)?.ok_or_else(|| Failure::bad(format!("{key}: required")))
    }

    /// An optional boolean.
    ///
    /// # Errors
    /// Present and not a boolean.
    pub fn opt_bool(&self, key: &str) -> Result<Option<bool>, Failure> {
        self.get(key)
            .map(|v| v.as_bool().ok_or_else(|| Failure::bad(format!("{key}: expected true or false"))))
            .transpose()
    }

    /// An optional hex string of bytes (`"b8e588"`, whitespace and `0x` ignored).
    ///
    /// # Errors
    /// Present and not hex.
    pub fn opt_hex(&self, key: &str) -> Result<Option<Vec<u8>>, Failure> {
        self.opt_str(key)?.map(|s| parse_hex(s).map_err(|e| Failure::bad(format!("{key}: {e}")))).transpose()
    }

    /// An optional JSON value of any kind, `None` if absent or null.
    #[must_use]
    pub fn opt_value(&self, key: &str) -> Option<&'a Value> {
        self.get(key)
    }

    /// A required JSON value of any kind (an inline document).
    ///
    /// # Errors
    /// Missing.
    pub fn value(&self, key: &str) -> Result<&'a Value, Failure> {
        self.get(key).ok_or_else(|| Failure::bad(format!("{key}: required")))
    }
}

/// The response line (no newline) for a reply.
#[must_use]
pub fn response(id: &Value, op: &str, reply: Reply) -> String {
    let v = match reply {
        Ok(result) => json!({"schema": SCHEMA, "id": id, "op": op, "ok": true, "result": result}),
        Err(f) => json!({"schema": SCHEMA, "id": id, "op": op, "ok": false,
            "error": {"code": f.code, "message": f.message}}),
    };
    v.to_string()
}

/// Bytes from a hex string: pairs of hex digits, with spaces, `_` and a leading `0x` allowed.
///
/// # Errors
/// An odd number of digits or a character that is not a hex digit.
pub fn parse_hex(s: &str) -> Result<Vec<u8>, String> {
    let t: String = s.trim().trim_start_matches("0x").chars().filter(|c| !c.is_whitespace() && *c != '_').collect();
    if !t.len().is_multiple_of(2) || !t.is_ascii() {
        return Err("expected pairs of hex digits".into());
    }
    (0..t.len() / 2)
        .map(|i| u8::from_str_radix(&t[2 * i..2 * i + 2], 16).map_err(|_| "not a hex digit".into()))
        .collect()
}

/// Lowercase hex of `bytes`.
#[must_use]
pub fn hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    bytes.iter().fold(String::with_capacity(bytes.len() * 2), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}
