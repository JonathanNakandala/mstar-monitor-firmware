//! Capability string grammar (MCCS 2.x): `(prot(monitor)type(lcd)cmds(01 02 ...)vcp(10 12 14(01 05) ...)mccs_ver(2.2))`.

use crate::frame::FRAGMENT;
use crate::report::{Finding, Severity};
use crate::vcp::{self, Kind};

/// One entry of `vcp(...)`: a code with an optional list of accepted values (which may nest).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct VcpEntry {
    /// The code (or value).
    pub code: u8,
    /// The parenthesised sub-list, if any.
    pub values: Option<Vec<VcpEntry>>,
}

/// A parsed capability string.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Caps {
    /// `(name, raw body)` of every top-level tag in order.
    pub tags: Vec<(String, String)>,
    /// `cmds(...)`.
    pub cmds: Vec<u8>,
    /// `vcp(...)`.
    pub vcp: Vec<VcpEntry>,
}

const KNOWN_TAGS: &[&str] = &[
    "prot",
    "type",
    "model",
    "cmds",
    "vcp",
    "mccs_ver",
    "vcpname",
    "asset_eep",
    "mpu",
    "mswhql",
    "vcp_ver",
    "edid",
    "vdif",
];

fn err(m: impl Into<String>) -> Finding {
    Finding::new("caps-grammar", Severity::Error, m)
}

fn warn(rule: &'static str, m: impl Into<String>) -> Finding {
    Finding::new(rule, Severity::Warn, m)
}

/// Splits `name(body)name(body)...` at depth 0. Returns the pairs and the first grammar error.
fn split_tags(inner: &str) -> (Vec<(String, String)>, Option<String>) {
    let (mut out, mut name, mut depth, mut body) = (Vec::new(), String::new(), 0usize, String::new());
    for (i, c) in inner.char_indices() {
        match c {
            '(' if depth == 0 => depth = 1,
            '(' => {
                depth += 1;
                body.push(c);
            }
            ')' if depth == 0 => return (out, Some(format!("unmatched ')' at {i}"))),
            ')' if depth == 1 => {
                depth = 0;
                out.push((std::mem::take(&mut name), std::mem::take(&mut body)));
            }
            ')' => {
                depth -= 1;
                body.push(c);
            }
            _ if depth > 0 => body.push(c),
            c if c.is_whitespace() => {}
            _ => name.push(c),
        }
    }
    let rest = (depth > 0)
        .then(|| "unbalanced '(': the string ends inside a group".to_owned())
        .or_else(|| (!name.is_empty()).then(|| format!("text {name:?} after the last group")));
    (out, rest)
}

fn hex2(tok: &str) -> Option<u8> {
    (tok.len() == 2 && tok.bytes().all(|b| b.is_ascii_hexdigit())).then(|| u8::from_str_radix(tok, 16).ok()).flatten()
}

/// Parses a list of hex tokens with optional `(...)` sub-lists. Collects findings for bad tokens.
fn parse_list(text: &str, what: &str, out: &mut Vec<Finding>) -> Vec<VcpEntry> {
    let mut stack: Vec<Vec<VcpEntry>> = vec![Vec::new()];
    let mut tok = String::new();
    let flush = |tok: &mut String, stack: &mut Vec<Vec<VcpEntry>>, out: &mut Vec<Finding>| {
        if tok.is_empty() {
            return;
        }
        match hex2(tok) {
            Some(code) => {
                if let Some(top) = stack.last_mut() {
                    top.push(VcpEntry { code, values: None });
                }
            }
            None => out.push(err(format!("{what}: {tok:?} is not a two-digit hex byte (missing space?)"))),
        }
        tok.clear();
    };
    for c in text.chars() {
        match c {
            '(' => {
                flush(&mut tok, &mut stack, out);
                stack.push(Vec::new());
            }
            ')' => {
                flush(&mut tok, &mut stack, out);
                if stack.len() < 2 {
                    out.push(err(format!("{what}: unmatched ')'")));
                    continue;
                }
                let inner = stack.pop().unwrap_or_default();
                match stack.last_mut().and_then(|t| t.last_mut()) {
                    Some(parent) => parent.values = Some(inner),
                    None => out.push(err(format!("{what}: a group with no code before it"))),
                }
            }
            c if c.is_whitespace() => flush(&mut tok, &mut stack, out),
            c => tok.push(c),
        }
    }
    flush(&mut tok, &mut stack, out);
    stack.into_iter().next().unwrap_or_default()
}

/// Parses and validates a capability string. The leading `(` and trailing `)` are required; trailing NULs are tolerated
/// with a warning (many displays pad).
#[must_use]
pub fn parse(text: &str) -> (Caps, Vec<Finding>) {
    let mut out = Vec::new();
    let mut caps = Caps::default();
    let trimmed = text.trim_end_matches('\0');
    if trimmed.len() != text.len() {
        out.push(warn(
            "caps-padding",
            format!("{} trailing NUL byte(s) after the closing parenthesis", text.len() - trimmed.len()),
        ));
    }
    if let Some(bad) = trimmed.chars().find(|c| !c.is_ascii() || c.is_ascii_control()) {
        out.push(err(format!("non-printable or non-ASCII character {bad:?}")));
    }
    let Some(inner) = trimmed.strip_prefix('(').and_then(|t| t.strip_suffix(')')) else {
        out.push(err("must start with '(' and end with ')'"));
        return (caps, out);
    };
    let (tags, bad) = split_tags(inner);
    out.extend(bad.map(err));
    for (name, _) in &tags {
        let lname = name.to_ascii_lowercase();
        if *name != lname {
            out.push(warn("caps-case", format!("tag {name:?} is not lower-case")));
        }
        let window = lname.strip_prefix("window").is_some_and(|n| n.parse::<u8>().is_ok());
        if !KNOWN_TAGS.contains(&lname.as_str()) && !window {
            out.push(Finding::new("caps-tag", Severity::Info, format!("tag {name:?} is not a standard MCCS tag")));
        }
    }
    for (tag, entries) in [("cmds", &mut Vec::new()), ("vcp", &mut Vec::new())] {
        let bodies: Vec<_> = tags.iter().filter(|(n, _)| n == tag).collect();
        if bodies.len() > 1 {
            out.push(warn("caps-duplicate", format!("tag {tag}( ) appears {} times", bodies.len())));
        }
        if let Some((_, body)) = bodies.first() {
            *entries = parse_list(body, tag, &mut out);
        } else {
            out.push(warn("caps-missing", format!("required tag {tag}( ) is missing")));
        }
        if tag == "cmds" {
            caps.cmds = entries.iter().map(|e| e.code).collect();
        } else {
            caps.vcp = std::mem::take(entries);
        }
    }
    for need in ["prot", "type"] {
        if !tags.iter().any(|(n, _)| n == need) {
            out.push(warn("caps-missing", format!("required tag {need}( ) is missing")));
        }
    }
    caps.tags = tags;
    out.extend(check_codes(&caps));
    (caps, out)
}

/// Checks the codes of a list, whatever form it came in.
#[must_use]
pub fn check_codes(caps: &Caps) -> Vec<Finding> {
    let mut out = Vec::new();
    for (a, b) in [(0x01, 0x02), (0xF3, 0xE3), (0xE2, 0xE4)] {
        let (ha, hb) = (caps.cmds.contains(&a), caps.cmds.contains(&b));
        if ha != hb {
            out.push(warn(
                "caps-cmds",
                format!(
                    "cmds lists {:02X} but not {:02X}: request and reply opcodes come in pairs",
                    if ha { a } else { b },
                    if ha { b } else { a }
                ),
            ));
        }
    }
    if caps.cmds.contains(&0xE3) && !caps.cmds.contains(&0xF3) {
        out.push(warn("caps-cmds", "capabilities reply listed without request"));
    }
    let mut seen = Vec::new();
    for e in &caps.vcp {
        if seen.contains(&e.code) {
            out.push(warn("caps-vcp-duplicate", format!("VCP {:02X} listed twice", e.code)));
        }
        seen.push(e.code);
        if e.code == 0 {
            out.push(err("VCP code 00 is reserved"));
        }
        match (vcp::lookup(e.code), &e.values) {
            (Some(f), Some(_)) if f.kind == Kind::Continuous => {
                out.push(warn("caps-values", format!("{:02X} ({}) is continuous but lists values", e.code, f.name)));
            }
            (None, _) if !vcp::is_manufacturer(e.code) => {
                out.push(Finding::new(
                    "caps-vcp-range",
                    Severity::Info,
                    format!("VCP {:02X}: {}", e.code, vcp::class(e.code)),
                ));
            }
            _ => {}
        }
    }
    out
}

/// Reassembles fragments read with `F3`/`E3`: `(offset, data)` in the order read. The result is the text and findings.
#[must_use]
pub fn reassemble(fragments: &[(u16, Vec<u8>)]) -> (String, Vec<Finding>) {
    let (mut out, mut text, mut next) = (Vec::new(), Vec::new(), 0usize);
    for (i, (offset, data)) in fragments.iter().enumerate() {
        if usize::from(*offset) != next {
            out.push(err(format!("fragment {i} at offset {offset}, expected {next}")));
        }
        if data.len() > FRAGMENT {
            out.push(err(format!("fragment {i} has {} bytes, maximum {FRAGMENT}", data.len())));
        }
        next = usize::from(*offset) + data.len();
        text.extend_from_slice(data);
    }
    if fragments.last().is_none_or(|(_, d)| d.len() == FRAGMENT) {
        out.push(warn(
            "caps-unterminated",
            "last fragment is full-size or absent: the string does not end with a short or empty fragment",
        ));
    }
    (String::from_utf8_lossy(&text).into_owned(), out)
}

#[cfg(test)]
mod tests;
