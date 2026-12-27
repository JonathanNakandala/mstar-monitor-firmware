//! Choosing a profile from a flash image: every check of a profile must match, exactly one profile may.

use super::Board;
use super::found::{SUGGESTION, found};
use std::fmt::Write;

/// A profile that matched, with what matched.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Match {
    /// Board id.
    pub board: String,
    /// One line per check (offset and bytes).
    pub reasons: Vec<String>,
}

/// The outcome of auto-detection.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Decision {
    /// Exactly one profile matches.
    Matched(Match),
    /// Several profiles match (their ids): a profile bug, never guessed.
    Ambiguous(Vec<String>),
    /// None matches; the text says why and what is known.
    Unknown(String),
}

impl Board {
    /// Whether the image is this board's: long enough for `flash.present`, every identity check equal.
    ///
    /// # Errors
    /// The first reason it is not.
    pub fn check_image(&self, image: &[u8]) -> Result<Match, String> {
        if self.identify.checks.is_empty() {
            return Err(format!("{}: a generic profile, it identifies no image", self.id));
        }
        if image.len() < self.flash.present as usize {
            return Err(format!(
                "{}: image is {} bytes, the board's dump has at least {}",
                self.id,
                image.len(),
                self.flash.present
            ));
        }
        if self.flash.prefix_only && image.len() >= self.flash.size as usize {
            return Err(format!("{}: a full-size image; this profile is for update images (flash prefixes)", self.id));
        }
        let mut reasons = Vec::new();
        for c in &self.identify.checks {
            let at = c.at as usize;
            let found = image.get(at..at + c.bytes.len());
            if found != Some(c.bytes.as_slice()) {
                return Err(format!("{}: bytes at {:#x} differ ({} expected)", self.id, c.at, hex(&c.bytes)));
            }
            reasons.push(format!("{:#x}: {}", c.at, hex(&c.bytes)));
        }
        Ok(Match { board: self.id.clone(), reasons })
    }
}

fn hex(b: &[u8]) -> String {
    b.iter().fold(String::new(), |mut s, x| {
        let _ = write!(s, "{x:02x}");
        s
    })
}

/// Looks for the one profile among `boards` that the image matches.
#[must_use]
pub fn detect(image: &[u8], boards: &[Board]) -> Decision {
    let mut hits = Vec::new();
    let mut why = Vec::new();
    // A profile without checks (the generic one) takes no part: it is chosen by name only.
    for b in boards.iter().filter(|b| !b.identify.checks.is_empty()) {
        match b.check_image(image) {
            Ok(m) => hits.push(m),
            Err(e) => why.push(e),
        }
    }
    match hits.len() {
        0 => Decision::Unknown(format!(
            "no board profile matches this image. Found: {}. {SUGGESTION} It may be an update image or another \
             family: there is no application-only boot mode yet. Tried {}: {}",
            found(image),
            why.len(),
            why.join("; ")
        )),
        1 => hits.pop().map_or_else(|| Decision::Unknown(String::new()), Decision::Matched),
        _ => Decision::Ambiguous(hits.into_iter().map(|m| m.board).collect()),
    }
}
