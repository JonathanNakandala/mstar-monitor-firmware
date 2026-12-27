//! Small typed accessors over `serde_json::Value`, with errors that name the line and the key.

use std::fs::File;
use std::io::{BufRead, BufReader, Lines};
use std::path::Path;

use serde_json::{Map, Value};

/// Why an record file could not be used.
#[derive(Debug, thiserror::Error)]
pub enum RecordError {
    /// The file could not be opened or read.
    #[error("reading {path}: {source}")]
    Io {
        /// File.
        path: String,
        /// Cause.
        source: std::io::Error,
    },
    /// A line is not valid JSON.
    #[error("{path} line {line}: {source}")]
    Json {
        /// File.
        path: String,
        /// 1-based line.
        line: usize,
        /// Cause.
        source: serde_json::Error,
    },
    /// A key is missing or has the wrong type.
    #[error("line {line}: field `{key}` missing or not {want}")]
    Field {
        /// 1-based line (0 when the document is one object).
        line: usize,
        /// Key.
        key: String,
        /// Expected type.
        want: &'static str,
    },
    /// A value that cannot be represented (for example a latch key above 32 bits in a `StateFields`).
    #[error("line {line}: {what}")]
    Unrepresentable {
        /// 1-based line.
        line: usize,
        /// What.
        what: String,
    },
}

/// An object with its line number, for error messages.
#[derive(Clone, Copy)]
pub(crate) struct Obj<'a> {
    pub(crate) map: &'a Map<String, Value>,
    pub(crate) line: usize,
}

impl<'a> Obj<'a> {
    pub(crate) fn of(v: &'a Value, line: usize) -> Result<Self, RecordError> {
        let map = v.as_object().ok_or(RecordError::Field { line, key: "<object>".into(), want: "an object" })?;
        Ok(Self { map, line })
    }

    fn bad(&self, key: &str, want: &'static str) -> RecordError {
        RecordError::Field { line: self.line, key: key.into(), want }
    }

    pub(crate) fn value(&self, key: &str) -> Result<&'a Value, RecordError> {
        self.map.get(key).ok_or_else(|| self.bad(key, "present"))
    }

    pub(crate) fn u64(&self, key: &str) -> Result<u64, RecordError> {
        self.value(key)?.as_u64().ok_or_else(|| self.bad(key, "an unsigned integer"))
    }

    pub(crate) fn u32(&self, key: &str) -> Result<u32, RecordError> {
        u32::try_from(self.u64(key)?).map_err(|_| self.bad(key, "a 32-bit integer"))
    }

    pub(crate) fn str(&self, key: &str) -> Result<&'a str, RecordError> {
        self.value(key)?.as_str().ok_or_else(|| self.bad(key, "a string"))
    }

    pub(crate) fn array(&self, key: &str) -> Result<&'a [Value], RecordError> {
        self.value(key)?.as_array().map(Vec::as_slice).ok_or_else(|| self.bad(key, "an array"))
    }

    /// `None` when the key is absent or null.
    pub(crate) fn opt(&self, key: &str) -> Option<&'a Value> {
        self.map.get(key).filter(|v| !v.is_null())
    }

    pub(crate) fn opt_str(&self, key: &str) -> Option<&'a str> {
        self.opt(key).and_then(Value::as_str)
    }

    pub(crate) fn err(&self, key: &str, want: &'static str) -> RecordError {
        self.bad(key, want)
    }
}

/// A lowercase hex string as bytes.
pub(crate) fn hex_bytes(s: &str, line: usize, key: &str) -> Result<Vec<u8>, RecordError> {
    let bad = || RecordError::Field { line, key: key.into(), want: "a hex string" };
    if !s.len().is_multiple_of(2) {
        return Err(bad());
    }
    (0..s.len() / 2)
        .map(|i| s.get(2 * i..2 * i + 2).and_then(|p| u8::from_str_radix(p, 16).ok()).ok_or_else(bad))
        .collect()
}

/// A hex string of exactly 32 bytes.
pub(crate) fn hex32(s: &str, line: usize, key: &str) -> Result<[u8; 32], RecordError> {
    hex_bytes(s, line, key)?.try_into().map_err(|_| RecordError::Field {
        line,
        key: key.into(),
        want: "a 64-digit hex string",
    })
}

/// `[[a, b], ...]` as pairs of unsigned integers.
pub(crate) fn pairs(items: &[Value], line: usize, key: &str) -> Result<Vec<(u64, u64)>, RecordError> {
    let bad = || RecordError::Field { line, key: key.into(), want: "an array of [int, int]" };
    items
        .iter()
        .map(|p| {
            let a = p.as_array().ok_or_else(bad)?;
            Ok((a.first().and_then(Value::as_u64).ok_or_else(bad)?, a.get(1).and_then(Value::as_u64).ok_or_else(bad)?))
        })
        .collect()
}

/// Lines of a JSON-lines file as parsed values, with 1-based line numbers; blank lines are skipped.
pub(crate) struct JsonLines {
    path: String,
    lines: Lines<BufReader<File>>,
    n: usize,
}

impl JsonLines {
    pub(crate) fn open(path: &Path) -> Result<Self, RecordError> {
        let p = path.display().to_string();
        let file = File::open(path).map_err(|source| RecordError::Io { path: p.clone(), source })?;
        Ok(Self { path: p, lines: BufReader::new(file).lines(), n: 0 })
    }
}

impl Iterator for JsonLines {
    type Item = Result<(usize, Value), RecordError>;

    fn next(&mut self) -> Option<Self::Item> {
        loop {
            self.n += 1;
            let text = match self.lines.next()? {
                Ok(t) => t,
                Err(source) => return Some(Err(RecordError::Io { path: self.path.clone(), source })),
            };
            if text.trim().is_empty() {
                continue;
            }
            return Some(serde_json::from_str(&text).map(|v| (self.n, v)).map_err(|source| RecordError::Json {
                path: self.path.clone(),
                line: self.n,
                source,
            }));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_round_trip_and_errors() {
        assert_eq!(hex_bytes("00ff10", 1, "k").unwrap(), [0, 255, 16]);
        assert!(hex_bytes("0", 1, "k").is_err());
        assert!(hex_bytes("zz", 1, "k").is_err());
        assert!(hex32("00", 1, "k").is_err());
    }

    #[test]
    fn missing_key_names_line_and_key() {
        let v: Value = serde_json::from_str(r#"{"a":1,"s":"x"}"#).unwrap();
        let o = Obj::of(&v, 7).unwrap();
        assert_eq!(o.u32("a").unwrap(), 1);
        let e = o.u64("nope").unwrap_err().to_string();
        assert!(e.contains("line 7") && e.contains("nope"), "{e}");
        assert!(o.u64("s").is_err());
    }
}
