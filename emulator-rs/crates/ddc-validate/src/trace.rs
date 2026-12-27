//! Traces: one line per frame, `<ms|-> > HEX` (host to display) or `<ms|-> < HEX` (display to host); `#` comments.
//! The leading `6E` is optional. Example: `0 > 51 82 01 10 AC` then `45 < 88 02 00 10 00 00 64 00 4B 8B`.

use crate::board::Rules;
use crate::frame::Dir;
use crate::msg::{check_buffer, check_pair, check_reply, check_request};
use crate::report::{Finding, parse_hex};
use crate::timing;

/// One trace line.
#[derive(Clone, Debug, PartialEq)]
pub struct Event {
    /// 1-based source line.
    pub line: usize,
    /// Time in ms, if the line has one.
    pub t: Option<f64>,
    /// Direction.
    pub dir: Dir,
    /// The frame bytes.
    pub bytes: Vec<u8>,
}

/// Parses a trace.
///
/// # Errors
/// `line N: reason` for the first bad line.
pub fn parse(text: &str) -> Result<Vec<Event>, String> {
    let mut out = Vec::new();
    for (i, raw) in text.lines().enumerate() {
        let line = raw.split('#').next().unwrap_or("").trim();
        if line.is_empty() {
            continue;
        }
        let at = |m: &str| format!("line {}: {m}", i + 1);
        let (ts, rest) = line.split_once(char::is_whitespace).ok_or_else(|| at("expected `<ms> <|> HEX`"))?;
        let t = if ts == "-" { None } else { Some(ts.parse::<f64>().map_err(|_| at("bad time"))?) };
        let (d, hex) = rest.trim_start().split_at_checked(1).ok_or_else(|| at("missing direction"))?;
        let dir = match d {
            ">" => Dir::Request,
            "<" => Dir::Reply,
            _ => return Err(at("direction must be > or <")),
        };
        out.push(Event { line: i + 1, t, dir, bytes: parse_hex(hex).map_err(|e| at(&e))? });
    }
    Ok(out)
}

/// Checks every frame, every request/reply pair and the timing between them. Findings carry the source line.
#[must_use]
pub fn check(events: &[Event], rules: &Rules) -> Vec<(usize, Finding)> {
    let mut out = Vec::new();
    let mut pending: Option<(&Event, crate::frame::Parsed)> = None;
    let mut last_request: Option<(f64, bool)> = None; // time, and whether it was "save settings"
    let settle = |pending: &mut Option<(&Event, crate::frame::Parsed)>, out: &mut Vec<(usize, Finding)>| {
        if let Some((e, p)) = pending.take() {
            out.extend(check_pair(&p, None).into_iter().map(|f| (e.line, f)));
        }
    };
    for e in events {
        match e.dir {
            Dir::Request => {
                settle(&mut pending, &mut out);
                let (p, fs) = check_request(&e.bytes, rules.family);
                out.extend(fs.into_iter().map(|f| (e.line, f)));
                out.extend(rules.buffer.and_then(|n| check_buffer(&p, n)).map(|f| (e.line, f)));
                if let (Some((a, saved)), Some(b)) = (last_request, e.t) {
                    let late = if saved { timing::after_save(b - a) } else { timing::host_gap(b - a) };
                    out.extend(late.map(|f| (e.line, f)));
                }
                last_request = e.t.map(|t| (t, p.opcode() == Some(0x0C))).or(last_request);
                pending = Some((e, p));
            }
            Dir::Reply => {
                let req = pending.take();
                let (p, fs) = check_reply(&e.bytes, req.as_ref().map(|(_, p)| p));
                out.extend(fs.into_iter().map(|f| (e.line, f)));
                if let Some((re, rp)) = req {
                    out.extend(check_pair(&rp, Some(&p)).into_iter().map(|f| (e.line, f)));
                    if let (Some(a), Some(b)) = (re.t, e.t) {
                        out.extend(timing::reply_wait(b - a).map(|f| (e.line, f)));
                    }
                } else {
                    out.push((
                        e.line,
                        Finding::new("unsolicited-reply", crate::Severity::Warn, "reply with no preceding request"),
                    ));
                }
            }
        }
    }
    settle(&mut pending, &mut out);
    out
}

#[cfg(test)]
mod tests;
