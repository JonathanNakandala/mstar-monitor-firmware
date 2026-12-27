//! Bulk-friendly access to the matcher for tools that want the form and its printed numbers, not a typed [`Insn`].
//! Nothing here allocates per instruction (see `mstar-py`, which scans whole images with it).
//!
//! [`Insn`]: crate::Insn

use crate::form::{Found, find};
use crate::operand::Operand;
use crate::spec::Ops;
use emu_core::Addr;

/// The form that matches the start of a buffer.
#[derive(Clone, Copy, Debug)]
pub struct Matched {
    /// The vendor mnemonic of the form (unique per form).
    pub name: &'static str,
    /// Length in bytes.
    pub len: usize,
    /// The instruction word, big-endian, `len` bytes.
    pub word: u32,
    form: &'static crate::form::Form,
}

/// Matches the form at the start of `bytes`; `None` for undecodable bytes and for a buffer that is too short.
#[must_use]
pub fn match_form(bytes: &[u8]) -> Option<Matched> {
    match find(bytes) {
        Found::Hit(form, word) => Some(Matched { name: form.name, len: form.len, word, form }),
        Found::Short | Found::Miss => None,
    }
}

impl Matched {
    /// Calls `f` with each printed operand, in vendor order, for the instruction at `pc` (with `pc` zero, a branch
    /// target is the encoded displacement as two's complement).
    pub fn for_each_operand(&self, pc: Addr, f: impl FnMut(&Operand)) {
        if let Ok(ops) = self.form.operands(self.word, pc) {
            let ops: Ops = ops;
            ops.as_slice().iter().for_each(f);
        }
    }
}

/// The instruction length that the top three bits of a first byte select (2, 3 or 4), whether or not a form with that
/// first byte exists. Code that walks instruction boundaries through data too uses this (`mstarfw.image.shingle`).
#[must_use]
pub const fn length_class(first: u8) -> usize {
    match first >> 5 {
        4 => 2,
        0..=3 => 3,
        _ => 4,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_match_agrees_with_decode_over_every_leading_pair() {
        for lead in 0..=u16::MAX {
            let [a, b] = lead.to_be_bytes();
            let bytes = [a, b, 0x5a, 0xc3];
            let Ok((insn, len)) = crate::decode(Addr::new(0), &bytes) else { continue };
            match match_form(&bytes) {
                Some(m) => {
                    assert_eq!((m.name, m.len), (insn.mnemonic().as_str(), len), "{bytes:02x?}");
                    assert_eq!(m.len, length_class(a), "{bytes:02x?}");
                    let mut ops = Vec::new();
                    m.for_each_operand(Addr::new(0), |op| ops.push(*op));
                    assert_eq!(ops, insn.operands(), "{bytes:02x?}");
                }
                None => assert_eq!(len, 1, "{bytes:02x?}"),
            }
        }
    }

    #[test]
    fn a_short_buffer_does_not_match() {
        assert!(match_form(&[]).is_none() && match_form(&[0x80]).is_none());
    }
}
