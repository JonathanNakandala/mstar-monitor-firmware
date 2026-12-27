//! JSON text as Python's `json.dumps` writes it (key order kept, ASCII only), for byte-identical
//! `pokes.json` and `blob.json`.

use std::fmt::Write as _;

/// A JSON value whose object keys keep their order.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum J {
    /// `null`
    Null,
    /// An integer.
    Int(i64),
    /// A string.
    Str(String),
    /// An array.
    Arr(Vec<J>),
    /// An object.
    Obj(Vec<(&'static str, J)>),
}

impl J {
    /// A string value.
    pub fn s(v: impl Into<String>) -> Self {
        Self::Str(v.into())
    }

    /// `json.dumps(v)`, or with `indent=1` when `indent` is true.
    #[must_use]
    pub fn dumps(&self, indent: bool) -> String {
        let mut out = String::new();
        self.write(&mut out, indent.then_some(0));
        out
    }

    fn write(&self, out: &mut String, level: Option<usize>) {
        match self {
            Self::Null => out.push_str("null"),
            Self::Int(v) => _ = write!(out, "{v}"),
            Self::Str(s) => quote(out, s),
            Self::Arr(a) => container(out, level, '[', ']', a.iter().map(|v| (None, v))),
            Self::Obj(o) => container(out, level, '{', '}', o.iter().map(|(k, v)| (Some(*k), v))),
        }
    }
}

fn container<'a>(
    out: &mut String,
    level: Option<usize>,
    open: char,
    close: char,
    items: impl ExactSizeIterator<Item = (Option<&'a str>, &'a J)>,
) {
    out.push(open);
    let inner = level.map(|l| l + 1);
    let empty = items.len() == 0;
    for (i, (key, value)) in items.enumerate() {
        if i > 0 {
            out.push_str(if inner.is_some() { "," } else { ", " });
        }
        if let Some(n) = inner {
            out.push('\n');
            out.push_str(&" ".repeat(n));
        }
        if let Some(k) = key {
            quote(out, k);
            out.push_str(": ");
        }
        value.write(out, inner);
    }
    if let (Some(n), false) = (level, empty) {
        out.push('\n');
        out.push_str(&" ".repeat(n));
    }
    out.push(close);
}

fn quote(out: &mut String, s: &str) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            ' '..='~' => out.push(c),
            _ => {
                for unit in c.encode_utf16(&mut [0; 2]) {
                    _ = write!(out, "\\u{unit:04x}");
                }
            }
        }
    }
    out.push('"');
}

/// Lower-case hex of bytes.
#[must_use]
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut s, b| {
        _ = write!(s, "{b:02x}");
        s
    })
}

/// SHA-256 of `bytes` as hex.
#[must_use]
pub fn sha(bytes: &[u8]) -> String {
    use sha2::{Digest, Sha256};
    hex(&Sha256::digest(bytes))
}
