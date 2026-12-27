//! Reads text that a user saved from `ddcutil` on their own computer: `capabilities` (best with `--verbose`) and `getvcp`
//! (normal or `--terse`), also both in one file. Lines that are not understood are counted, never shown: `ddcutil detect`
//! prints serial numbers. Written from the documented format; it differs a little between versions.

use crate::caps::{self, Caps, VcpEntry};
use crate::report::{Finding, Severity};
use crate::vcp::{self, Access, Kind};

/// What `getvcp` said about one code.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum State {
    /// A setting with a range.
    Range {
        /// Current value.
        current: u16,
        /// The monitor's maximum.
        max: u16,
    },
    /// One of several values (the low byte), if the line shows it.
    Choice(Option<u8>),
    /// The monitor says it does not support the code.
    Unsupported,
    /// `ddcutil` could not read it.
    Failed,
}

/// The parts of the text that were understood.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Saved {
    /// The capability string itself (`--verbose`), with its line.
    pub text: Option<(usize, String)>,
    /// The codes from the readable listing.
    pub listing: Caps,
    /// `(line, code, state)` of every `getvcp` line.
    pub values: Vec<(usize, u8, State)>,
    /// Lines with text that were not used.
    pub skipped: usize,
}

fn byte(text: &str) -> Option<u8> {
    let t = text.trim_start_matches("0x").trim_start_matches('x');
    (t.len() == 2).then(|| u8::from_str_radix(t, 16).ok()).flatten()
}

fn after<'a>(text: &'a str, key: &str) -> Option<&'a str> {
    text.find(key).and_then(|i| text.get(i + key.len()..))
}

fn number_after(text: &str, key: &str) -> Option<u16> {
    let rest = after(text, key)?.trim_start();
    rest.split(|c: char| !c.is_ascii_digit()).next()?.parse().ok()
}

/// `VCP code 0x10 (Brightness): current value = 50, max value = 100`.
fn long_value(line: &str) -> Option<(u8, State)> {
    let rest = line.strip_prefix("VCP code ")?;
    let code = byte(rest.split_whitespace().next()?)?;
    let value = after(rest, "):")?.trim();
    let lower = value.to_ascii_lowercase();
    let state = if let (Some(current), Some(max)) =
        (number_after(value, "current value ="), number_after(value, "max value ="))
    {
        State::Range { current, max }
    } else if lower.contains("unsupported") || lower.contains("not supported") {
        State::Unsupported
    } else if ["error", "failed", "retries", "invalid"].iter().any(|w| lower.contains(w)) {
        State::Failed
    } else {
        State::Choice(after(value, "sl=0x").and_then(|v| v.get(..2)).and_then(byte))
    };
    Some((code, state))
}

/// `VCP 10 C 50 100`, `VCP 60 SNC x0f`, `VCP E0 CNC x00 x01 x00 x02`, `VCP 62 ERR`.
fn terse_value(line: &str) -> Option<(u8, State)> {
    let words: Vec<&str> = line.split_whitespace().collect();
    let ["VCP", code, kind, rest @ ..] = words.as_slice() else { return None };
    let state = match (*kind, rest) {
        ("C", [current, max]) => State::Range { current: current.parse().ok()?, max: max.parse().ok()? },
        ("SNC" | "CNC", [.., low]) => State::Choice(byte(low)),
        ("T", _) => State::Choice(None),
        ("ERR", _) => State::Failed,
        _ => return None,
    };
    Some((byte(code)?, state))
}

/// The capability string in `Unparsed capabilities string: (...)`.
fn raw_text(line: &str) -> Option<&str> {
    let head = line.split('(').next().unwrap_or(line).to_ascii_lowercase();
    let marked = head.trim_end().ends_with("string:") && (head.contains("unparsed") || head.contains("capabilities"));
    marked.then(|| line.split_once(':').map(|(_, t)| t.trim())).flatten()
}

/// Reads the text.
///
/// # Errors
/// Nothing in it could be used, or it holds the lists of two monitors.
pub fn parse(text: &str) -> Result<Saved, String> {
    let mut out = Saved::default();
    let mut in_values = false;
    for (i, raw) in text.lines().enumerate() {
        let line = raw.trim();
        let first = |s: &str| s.split_whitespace().next().and_then(byte);
        if line.is_empty() {
            continue;
        }
        if let Some(t) = raw_text(line) {
            if out.text.is_some() {
                return Err(format!("line {}: a second list of codes: save one file for each monitor", i + 1));
            }
            out.text = Some((i + 1, t.to_owned()));
        } else if let Some((code, state)) = long_value(line).or_else(|| terse_value(line)) {
            out.values.push((i + 1, code, state));
        } else if let Some(op) = line.strip_prefix("Op Code:").and_then(first) {
            out.listing.cmds.push(op);
        } else if let Some(code) = line.strip_prefix("Feature:").and_then(first) {
            out.listing.vcp.push(VcpEntry { code, values: None });
            in_values = false;
        } else if let Some(rest) = line.strip_prefix("Values:") {
            in_values = true;
            add_values(&mut out.listing, rest.split_whitespace().map_while(byte));
        } else if let Some(value) = line.split_once(':').and_then(|(v, _)| byte(v)).filter(|_| in_values) {
            add_values(&mut out.listing, std::iter::once(value));
        } else {
            in_values = false;
            out.skipped += 1;
        }
    }
    if out.text.is_none() && out.listing.vcp.is_empty() && out.values.is_empty() {
        return Err("no list of codes and no value found in this file. Save one with\n  \
                    ddcutil capabilities --verbose > monitor.txt"
            .into());
    }
    Ok(out)
}

fn add_values(listing: &mut Caps, values: impl Iterator<Item = u8>) {
    if let Some(entry) = listing.vcp.last_mut() {
        entry.values.get_or_insert_with(Vec::new).extend(values.map(|code| VcpEntry { code, values: None }));
    }
}

/// The list of codes and everything found, with the line of the file.
#[must_use]
pub fn check(saved: &Saved) -> (Caps, Vec<(usize, Finding)>) {
    let (caps, line, mut found) = match &saved.text {
        Some((line, text)) => {
            let (caps, f) = caps::parse(text);
            (caps, *line, f)
        }
        None if saved.listing.vcp.is_empty() => (Caps::default(), 1, Vec::new()),
        None => {
            let mut f = caps::check_codes(&saved.listing);
            f.push(Finding::new("caps-no-text", Severity::Info, "only the readable listing is in the file"));
            (saved.listing.clone(), 1, f)
        }
    };
    let mut out: Vec<(usize, Finding)> = found.drain(..).map(|f| (line, f)).collect();
    for (line, code, state) in &saved.values {
        out.extend(value(&caps, *code, *state).into_iter().map(|f| (*line, f)));
    }
    (caps, out)
}

fn value(caps: &Caps, code: u8, state: State) -> Vec<Finding> {
    let entry = caps.vcp.iter().find(|e| e.code == code);
    let known = vcp::lookup(code);
    let name = known.map_or("not a standard code", |f| f.name);
    let warn = |rule, m: String| Finding::new(rule, Severity::Warn, format!("{code:02X} ({name}): {m}"));
    let mut out = Vec::new();
    match state {
        State::Range { current, max } => {
            if current > max {
                out.push(warn("vcp-over-max", format!("current {current}, maximum {max}")));
            }
            if max == 0 && known.is_some_and(|f| f.kind == Kind::Continuous) {
                out.push(warn("vcp-zero-max", "maximum 0".into()));
            }
        }
        State::Choice(Some(v)) => {
            let listed = entry.and_then(|e| e.values.as_ref()).filter(|l| !l.is_empty());
            if listed.is_some_and(|l| l.iter().all(|e| e.code != v)) {
                out.push(warn("value-unlisted", format!("current value {v:02X} is not in the list")));
            }
        }
        State::Unsupported if entry.is_some() && known.is_none_or(|f| f.access != Access::WriteOnly) => {
            out.push(warn("listed-unsupported", "in the list, but \"not supported\" when asked".into()));
        }
        State::Choice(None) | State::Unsupported => {}
        State::Failed => out.push(warn("read-failed", "ddcutil reports an error".into())),
    }
    let answered = matches!(state, State::Range { .. } | State::Choice(_));
    if answered && !caps.vcp.is_empty() && entry.is_none() {
        out.push(Finding::new("answers-unlisted", Severity::Info, format!("{code:02X} ({name}): not in the list")));
    }
    out
}

#[cfg(test)]
mod tests;
