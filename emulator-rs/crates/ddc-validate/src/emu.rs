//! Runs payloads through the offline Rust emulator (`emu ddc`, a child process) and judges what comes back.
//! Nothing here opens a device: the only external program is the emulator binary the caller names.

use crate::frame::{build_reply, build_request};
use crate::msg::{check_pair, check_reply, check_request};
use crate::report::{Finding, Severity, hex, parse_hex};
use crate::vendor::Family;
use std::path::Path;
use std::process::Command;

/// What `emu ddc` reported for one payload.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Run {
    /// Payload sent (opcode first; the emulator adds source, length and checksum).
    pub sent: Vec<u8>,
    /// `replied`, `no reply`, `hang`, `the main loop did not take the message`, or an emulator error text.
    pub ended: String,
    /// Reply as `LEN data CK` (no 0x6E), empty if none.
    pub reply: Vec<u8>,
    /// Register address of a hang.
    pub hung_at: Option<u32>,
}

/// Parses one `ddc:N sent X ended E reply R hung_at H pc ...` line.
#[must_use]
pub fn parse_line(line: &str) -> Option<Run> {
    let rest = line.strip_prefix("ddc:")?;
    let (_, rest) = rest.split_once(" sent ")?;
    let (sent, rest) = rest.split_once(" ended ")?;
    let (head, tail) = rest.split_once(" hung_at ")?;
    let at = head.rfind(" reply ").or_else(|| head.strip_suffix(" reply").map(str::len))?;
    let (ended, reply) = (head.get(..at)?, head.get(at + 7..).unwrap_or(""));
    let hung = tail.split_whitespace().next()?;
    Some(Run {
        sent: parse_hex(sent).ok()?,
        ended: ended.to_owned(),
        reply: parse_hex(reply).ok()?,
        hung_at: u32::from_str_radix(hung.trim_start_matches("0x"), 16).ok().filter(|_| hung != "-"),
    })
}

/// Runs `emu ddc IMAGE [extra] --msg ...` in chunks and returns one [`Run`] per payload, in order.
///
/// # Errors
/// The emulator could not be started, exited with an error, or printed fewer runs than payloads.
pub fn run(emu: &Path, image: &Path, payloads: &[Vec<u8>], chunk: usize, extra: &[String]) -> Result<Vec<Run>, String> {
    let mut all = Vec::new();
    for part in payloads.chunks(chunk.max(1)) {
        let mut cmd = Command::new(emu);
        cmd.arg("ddc").arg(image).args(extra);
        for p in part {
            cmd.arg("--msg").arg(hex(p));
        }
        let o = cmd.output().map_err(|e| format!("cannot run {}: {e}", emu.display()))?;
        if !o.status.success() {
            return Err(format!("emu ddc failed: {}", String::from_utf8_lossy(&o.stderr).lines().last().unwrap_or("")));
        }
        let runs: Vec<Run> = String::from_utf8_lossy(&o.stdout).lines().filter_map(parse_line).collect();
        if runs.len() != part.len() {
            return Err(format!("emu ddc printed {} results for {} messages", runs.len(), part.len()));
        }
        all.extend(runs);
    }
    Ok(all)
}

/// Judges one run: the request is rebuilt from the payload, the reply (if any) is checked as a display reply and as the
/// answer to that request. Findings about the request itself (a deliberately malformed fuzz payload) are not reported:
/// only what the display did.
#[must_use]
pub fn judge(r: &Run, family: Family) -> Vec<Finding> {
    let (req, _) = check_request(&build_request(&r.sent), family);
    let mut out = Vec::new();
    match r.ended.as_str() {
        "replied" => {
            let (rep, fs) = check_reply(&r.reply, Some(&req));
            out.extend(fs);
            out.extend(check_pair(&req, Some(&rep)));
        }
        "no reply" => out.extend(check_pair(&req, None)),
        "hang" => out.push(Finding::new(
            "hang",
            Severity::Error,
            format!(
                "bus hang at {} (the emulator takes a register bank as not clocked, or a real hang)",
                r.hung_at.map_or_else(|| "an unknown address".into(), |a| format!("{a:#010x}"))
            ),
        )),
        other => {
            out.push(Finding::new("dropped", Severity::Warn, format!("{other}: message never reached the parser")));
        }
    }
    out
}

/// A synthetic run, for tests.
#[must_use]
pub fn synthetic(sent: &[u8], reply_data: Option<&[u8]>) -> Run {
    Run {
        sent: sent.to_vec(),
        ended: if reply_data.is_some() { "replied" } else { "no reply" }.into(),
        reply: reply_data.map(|d| build_reply(d).get(1..).unwrap_or(&[]).to_vec()).unwrap_or_default(),
        hung_at: None,
    }
}

#[cfg(test)]
mod tests;
