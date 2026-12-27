//! Opcode-level rules: the shape of each request and reply opcode, and request/reply pairs.

use crate::frame::{Dir, FRAGMENT, Parsed, check};
use crate::report::{Finding, Severity};
use crate::vcp::{self, Access, Kind};
use crate::vendor::{self, Family};

fn err(rule: &'static str, m: impl Into<String>) -> Finding {
    Finding::new(rule, Severity::Error, m)
}

fn warn(rule: &'static str, m: impl Into<String>) -> Finding {
    Finding::new(rule, Severity::Warn, m)
}

fn byte_or_none(b: Option<&u8>) -> String {
    b.map_or_else(|| "without a code".into(), |b| format!("for {b:02X}"))
}

/// Required data length of a standard request opcode: `(min, max)`.
const fn request_len(op: u8) -> Option<(usize, usize)> {
    match op {
        0x01 => Some((2, 2)),
        0x03 | 0xE2 => Some((4, 4)),
        0x07 | 0x0C | 0xF1 => Some((1, 1)),
        0xF3 => Some((3, 3)),
        0xE7 => Some((4, 4 + FRAGMENT)),
        _ => None,
    }
}

/// Checks a request frame in full: shape, then opcode rules, then vendor labels.
#[must_use]
pub fn check_request(raw: &[u8], family: Family) -> (Parsed, Vec<Finding>) {
    let (p, mut out) = check(Dir::Request, raw);
    let Some(&op) = p.data.first() else {
        out.push(warn("empty-request", "a request with no data (no opcode)"));
        return (p, out);
    };
    let overloaded = family != Family::Standard && op == 0xF1;
    if let (Some((lo, hi)), false) = (request_len(op), overloaded)
        && !(lo..=hi).contains(&p.data.len())
    {
        out.push(err(
            "opcode-length",
            format!("opcode {op:02X} takes {lo}..={hi} data bytes, frame has {}", p.data.len()),
        ));
    }
    if let (0x01 | 0x03, Some(&code)) = (op, p.data.get(1)) {
        out.extend(vcp_access(op, code));
    }
    out.extend(vendor::label_request(family, &p.data));
    (p, out)
}

/// Whether the message (length byte, data, checksum) fits the receive buffer of this board.
#[must_use]
pub fn check_buffer(p: &Parsed, buffer: usize) -> Option<Finding> {
    let n = p.data.len() + 2;
    (n > buffer).then(|| warn("long-request", format!("{n} bytes to store, the receive buffer has {buffer}")))
}

fn vcp_access(op: u8, code: u8) -> Option<Finding> {
    let feat = vcp::lookup(code);
    match (op, feat) {
        (0x01, Some(x)) if x.access == Access::WriteOnly => Some(warn(
            "vcp-access",
            format!("Get VCP {code:02X} ({}): feature is write-only, expect an unsupported reply", x.name),
        )),
        (0x03, Some(x)) if x.access == Access::ReadOnly => {
            Some(err("vcp-access", format!("Set VCP {code:02X} ({}): feature is read-only", x.name)))
        }
        (_, None) if code == 0 => Some(err("vcp-range", "VCP code 0x00 is reserved")),
        (_, None) if !vcp::is_manufacturer(code) => {
            Some(Finding::new("vcp-range", Severity::Info, format!("VCP {code:02X}: {}", vcp::class(code))))
        }
        _ => None,
    }
}

/// Checks a reply frame in full. `request` is the request it answers, when known.
#[must_use]
pub fn check_reply(raw: &[u8], request: Option<&Parsed>) -> (Parsed, Vec<Finding>) {
    let (p, mut out) = check(Dir::Reply, raw);
    let Some(&op) = p.data.first() else {
        return (p, out); // the null message: valid on its own, judged in `check_pair`
    };
    let n = p.data.len();
    match op {
        0x02 => out.extend(vcp_reply(&p, request)),
        0xE3 if !(3..=3 + FRAGMENT).contains(&n) => {
            out.push(err("opcode-length", format!("capabilities reply of {n} data bytes (3..=35)")));
        }
        0xE4 if !(4..=4 + FRAGMENT).contains(&n) => {
            out.push(err("opcode-length", format!("table reply of {n} data bytes (4..=36)")));
        }
        0x4E if n != 6 => out.push(err("opcode-length", format!("timing reply of {n} data bytes, expected 6"))),
        _ if !vendor::STANDARD_REPLY.contains(&op) => {
            out.push(Finding::new(
                "vendor",
                Severity::Info,
                format!("reply opcode {op:02X} is not a standard reply (vendor group)"),
            ));
        }
        _ => {}
    }
    (p, out)
}

fn vcp_reply(p: &Parsed, request: Option<&Parsed>) -> Vec<Finding> {
    let d = &p.data;
    if d.len() != 8 {
        return vec![err("opcode-length", format!("Get VCP reply of {} data bytes, expected 8", d.len()))];
    }
    let mut out = Vec::new();
    let &[_, res, code, ty, mh, ml, ch, cl] = d.as_slice() else { return out };
    let (max, cur) = (u16::from_be_bytes([mh, ml]), u16::from_be_bytes([ch, cl]));
    if res > 1 {
        out.push(err("vcp-result", format!("result code {res:#04X}: only 00 (no error) and 01 (unsupported) exist")));
    }
    if ty > 1 {
        out.push(err("vcp-type", format!("type {ty:#04X}: only 00 (set parameter) and 01 (momentary) exist")));
    }
    if res == 1 && (max != 0 || cur != 0) {
        out.push(warn("vcp-unsupported-values", "unsupported reply should carry zero max and current"));
    }
    if res == 0 && ty == 0 && cur > max {
        out.push(warn("vcp-over-max", format!("current {cur} exceeds maximum {max}")));
    }
    if let Some(f) = vcp::lookup(code)
        && res == 0
        && f.kind == Kind::Continuous
        && max == 0
    {
        out.push(warn("vcp-zero-max", format!("{code:02X} ({}) is continuous but reports maximum 0", f.name)));
    }
    if let Some(r) = request.filter(|r| r.opcode() == Some(1))
        && r.data.get(1) != Some(&code)
    {
        out.push(err("pair-code", format!("replied for VCP {code:02X}, asked {}", byte_or_none(r.data.get(1)))));
    }
    out
}

/// What the reply to `request` must look like, judged on both parsed messages (`reply` is `None` for no reply at all).
#[must_use]
pub fn check_pair(request: &Parsed, reply: Option<&Parsed>) -> Vec<Finding> {
    let Some(op) = request.opcode() else { return Vec::new() };
    let expects = match op {
        0x01 => Some(0x02),
        0xF3 => Some(0xE3),
        0xE2 => Some(0xE4),
        0x07 => Some(0x4E),
        0xF1 => Some(0xE1),
        _ => None,
    };
    let Some(r) = reply else {
        return expects
            .map(|_| warn("missing-reply", format!("no reply to opcode {op:02X} (spec: reply or null message)")))
            .into_iter()
            .collect();
    };
    match (expects, r.opcode()) {
        (Some(_), None) if op == 0x01 => vec![warn(
            "null-reply",
            "null message in answer to a Get VCP: the spec wants a reply, with result 01 for an unsupported feature",
        )],
        (None, Some(rop)) if matches!(op, 0x03 | 0x0C | 0xE7) => {
            vec![warn("unexpected-reply", format!("opcode {op:02X} has no reply in the spec, got {rop:02X}"))]
        }
        (Some(want), Some(got)) if want != got && !(op == 0xF1 && got != 0xE1) => {
            vec![err("pair-opcode", format!("request {op:02X} answered with {got:02X}, expected {want:02X}"))]
        }
        (Some(0xE3), Some(0xE3)) if r.data.get(1..3) != request.data.get(1..3) => {
            vec![err("pair-offset", "capabilities reply does not echo the requested offset")]
        }
        (Some(0xE4), Some(0xE4)) if r.data.get(1..4) != request.data.get(1..4) => {
            vec![err("pair-offset", "table reply does not echo code and offset")]
        }
        _ => Vec::new(),
    }
}

#[cfg(test)]
mod tests;
