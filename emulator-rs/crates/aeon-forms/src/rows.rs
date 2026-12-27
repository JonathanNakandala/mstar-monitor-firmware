//! The generated instruction stream and the decoder's verdict on each word.

use crate::corners::{Purpose, corners};
use crate::pattern::Pattern;
use emu_aeon_decode::{Insn, decode, form_rows, vendor_text};
use emu_core::Addr;

/// The decoder's verdict on one generated word.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Verdict {
    /// Decoded as the form that produced it, with the whole length.
    Ok,
    /// Decoded as another form (an overlap in the tables, resolved by most fixed bits).
    Shadowed(String),
    /// Not decoded at all.
    Unknown,
    /// Decode-only probe behaved as required (ignored bits do not change the text; reserved bits reject the form).
    ProbeOk,
    /// Decode-only probe failed.
    ProbeFail(String),
}

impl Verdict {
    /// One word for the TSV.
    #[must_use]
    pub fn label(&self) -> String {
        match self {
            Self::Ok => "ok".into(),
            Self::Shadowed(m) => format!("shadowed:{m}"),
            Self::Unknown => "unknown".into(),
            Self::ProbeOk => "probe-ok".into(),
            Self::ProbeFail(why) => format!("probe-fail:{why}"),
        }
    }
}

/// One line of the stream.
#[derive(Clone, Debug)]
pub struct Row {
    /// Form that produced the word.
    pub form: &'static str,
    /// Corner kind.
    pub kind: String,
    /// What it is for.
    pub purpose: Purpose,
    /// Address the word is placed at (and decoded at).
    pub pc: u32,
    /// The bytes.
    pub bytes: Vec<u8>,
    /// Vendor text from the decoder (empty when unknown).
    pub text: String,
    /// The verdict.
    pub verdict: Verdict,
}

/// Decodes `bytes` at `pc` -> (vendor text, length, form mnemonic) or `None` for undecodable bytes.
#[must_use]
pub fn decode_text(pc: u32, bytes: &[u8]) -> Option<(String, usize, String)> {
    let (insn, len) = decode(Addr::new(pc), bytes).ok()?;
    if matches!(insn, Insn::Unknown { .. }) {
        return None;
    }
    let text = vendor_text(&insn.to_string());
    let mnemonic = text.split_whitespace().next().unwrap_or("").to_owned();
    Some((text, len, mnemonic))
}

fn judge(p: &Pattern, purpose: Purpose, pc: u32, bytes: &[u8], typical: &[u8]) -> (String, Verdict) {
    let got = decode_text(pc, bytes);
    let text = got.as_ref().map(|g| g.0.clone()).unwrap_or_default();
    let same_form = got.as_ref().is_some_and(|g| g.2 == p.name && g.1 == p.len);
    let verdict = match purpose {
        Purpose::Canonical => match got {
            None => Verdict::Unknown,
            Some(_) if same_form => Verdict::Ok,
            Some((_, _, m)) => Verdict::Shadowed(m),
        },
        Purpose::IgnoredBits => {
            let want = decode_text(pc, typical).map(|g| g.0);
            if got.as_ref().map(|g| &g.0) == want.as_ref() && same_form {
                Verdict::ProbeOk
            } else {
                Verdict::ProbeFail(format!("text {text:?} vs typical {want:?}"))
            }
        }
        Purpose::ReservedBits => {
            if same_form {
                Verdict::ProbeFail("still decodes as the form".into())
            } else {
                Verdict::ProbeOk
            }
        }
    };
    (text, verdict)
}

/// Every corner word of every form, laid out one after the other from `start`.
#[must_use]
pub fn generate(start: u32) -> Vec<Row> {
    let mut rows = Vec::new();
    let mut pc = start;
    for (name, pattern, _) in form_rows() {
        let Some(p) = Pattern::parse(name, pattern) else { continue };
        let cs = corners(&p);
        let typical = cs.first().map(|c| p.bytes(c.word)).unwrap_or_default();
        for c in cs {
            let bytes = p.bytes(c.word);
            let (text, verdict) = judge(&p, c.purpose, pc, &bytes, &typical);
            rows.push(Row { form: name, kind: c.kind, purpose: c.purpose, pc, bytes, text, verdict });
            pc = pc.wrapping_add(p.len as u32);
        }
    }
    rows
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_forms_are_generated_and_most_decode_as_themselves() {
        let rows = generate(0x1000);
        let forms: std::collections::BTreeSet<_> = rows.iter().map(|r| r.form).collect();
        assert_eq!(forms.len(), 508);
        let ok = rows.iter().filter(|r| r.verdict == Verdict::Ok).count();
        assert!(ok * 10 > rows.len() * 8, "{ok} of {}", rows.len());
    }

    #[test]
    fn probes_pass() {
        let bad: Vec<_> = generate(0x1000).into_iter().filter(|r| matches!(r.verdict, Verdict::ProbeFail(_))).collect();
        assert!(bad.is_empty(), "{:?}", bad.iter().take(3).map(|r| (r.form, &r.kind)).collect::<Vec<_>>());
    }
}
