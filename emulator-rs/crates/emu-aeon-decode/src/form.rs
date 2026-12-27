//! The vendor opcode forms, compiled from the generated rows in `tables/`, and the matcher.
//!
//! Pattern characters: `0` and `1` must match; `-` is a reserved bit that must be zero; `.` is a reserved bit the vendor
//! decoder ignores [C: found by comparing with the vendor's listing]; any other character names a
//! field, whose bits are concatenated most significant first. The first byte selects the candidate forms (all of one
//! length, checked by a test); among them the form with the most fixed bits wins, ties keep the table order [C: the
//! listing agrees on all 720,444 instructions].

use crate::groups::{Group, classify_hinted, probe, split};
use crate::index::{Index, Lookup, Shape};
use crate::insn::{Enc, Insn};
use crate::spec::{MAX_OPS, NumSpec, Ops, Pick, Spec, dummy, extract};
use crate::tables::{ALL, Row};
use emu_core::{Addr, EmuResult};
use std::sync::OnceLock;

/// One compiled form.
#[derive(Debug)]
pub(crate) struct Form {
    pub(crate) name: &'static str,
    pub(crate) len: usize,
    mask: u32,
    value: u32,
    specs: Vec<Spec>,
    nonzero: Option<Pick>,
    /// The encoding (`None` if the name's prefix disagrees with the length) and the base mnemonic.
    enc: Option<Enc>,
    base: &'static str,
    /// The group that takes this form (see [`probe`]); `None` for a form only `Insn::Ext` carries.
    group: Option<Group>,
    /// The table row, for the tests.
    #[cfg(test)]
    pub(crate) row: Row,
}

/// Forms that the vendor decoder rejects when the named field is zero (the encoding is shared with the cache forms).
const NONZERO: &[(&str, char)] = &[("bg.lbs", '?')];

/// Result of matching a byte string.
pub(crate) enum Found {
    /// A form and the instruction word (big-endian, `len` bytes).
    Hit(&'static Form, u32),
    /// A candidate exists but the buffer is shorter than its length.
    Short,
    /// No form matches.
    Miss,
}

struct Table {
    forms: Vec<Form>,
    index: Index,
}

fn parse_spec(text: &str, fields: &[(char, Vec<u8>)]) -> Option<Spec> {
    let pick = |name: char| {
        let places = fields.iter().find(|(k, _)| *k == name).map_or(&[][..], |(_, p)| p.as_slice());
        Pick::new(name, places)
    };
    let mut chars = text.chars();
    let lead = chars.next()?;
    let rest: Vec<char> = chars.collect();
    let num = |rest: &[char]| -> Option<NumSpec> {
        let field = *rest.first()?;
        let signed = *rest.get(1)? == 's';
        let shift = rest.get(2)?.to_digit(10)?;
        Some(NumSpec::new(pick(field), signed, shift))
    };
    match lead {
        'r' => Some(Spec::Reg(pick(*rest.first()?))),
        'v' => Some(Spec::Vreg(pick(*rest.first()?))),
        'a' | 'q' => Some(Spec::Tag(lead, pick(*rest.first()?))),
        'i' => Some(Spec::Imm(num(&rest)?)),
        't' => Some(Spec::Target(num(&rest)?)),
        'm' => Some(Spec::Mem(num(&rest)?, pick('A'))),
        _ => None,
    }
}

fn compile(row: &Row) -> Option<Form> {
    let (name, pattern, spec) = *row;
    let bits = pattern.len();
    let (mut mask, mut value) = (0u32, 0u32);
    let mut fields: Vec<(char, Vec<u8>)> = Vec::new();
    for (i, c) in pattern.chars().enumerate() {
        let place = u8::try_from(bits - 1 - i).ok()?;
        match c {
            '0' | '-' => mask |= 1 << place,
            '1' => {
                mask |= 1 << place;
                value |= 1 << place;
            }
            '.' => {}
            _ => match fields.iter_mut().find(|(k, _)| *k == c) {
                Some((_, places)) => places.push(place),
                None => fields.push((c, vec![place])),
            },
        }
    }
    let specs: Vec<Spec> = if spec.is_empty() {
        Vec::new()
    } else {
        spec.split(',').map(|t| parse_spec(t, &fields)).collect::<Option<_>>()?
    };
    if specs.len() > MAX_OPS {
        return None;
    }
    let nonzero = NONZERO.iter().find(|(n, _)| *n == name).map(|(_, f)| {
        let places = fields.iter().find(|(k, _)| k == f).map_or(&[][..], |(_, p)| p.as_slice());
        Pick::new(*f, places)
    });
    let len = bits / 8;
    let (enc, base) = split(name, len);
    let group = probe(name, len, &dummy(&specs));
    Some(Form {
        name,
        len,
        mask,
        value,
        specs,
        nonzero,
        enc,
        base,
        group,
        #[cfg(test)]
        row: *row,
    })
}

fn build() -> Table {
    let mut forms: Vec<Form> = ALL.iter().flat_map(|rows| rows.iter()).filter_map(compile).collect();
    forms.sort_by_key(|f| std::cmp::Reverse(f.mask.count_ones()));
    let shapes: Vec<Shape> = forms.iter().map(|f| Shape { mask: f.mask, value: f.value, len: f.len }).collect();
    let index = Index::build(&shapes);
    Table { forms, index }
}

fn table() -> &'static Table {
    static TABLE: OnceLock<Table> = OnceLock::new();
    TABLE.get_or_init(build)
}

/// Every compiled form (used by the tests).
#[cfg(test)]
pub(crate) fn all_forms() -> &'static [Form] {
    &table().forms
}

/// The length of the forms a first byte announces, 0 if none (used by the tests).
#[cfg(test)]
pub(crate) fn candidate_length(first: u8) -> usize {
    table().index.first_len(first)
}

/// Finds the form for the bytes at the start of `bytes`.
pub(crate) fn find(bytes: &[u8]) -> Found {
    let t = table();
    let (candidates, len) = match t.index.lookup(bytes) {
        Lookup::Miss => return Found::Miss,
        Lookup::Short => return Found::Short,
        Lookup::Cands(c, len) => (c, len),
    };
    let Some(raw) = bytes.get(..len) else { return Found::Short };
    let word = raw.iter().fold(0u32, |acc, b| acc << 8 | u32::from(*b));
    for cand in candidates {
        if word & cand.mask != cand.value {
            continue;
        }
        let Some(form) = t.forms.get(cand.index) else { continue };
        if form.nonzero.as_ref().is_none_or(|p| p.value(word).is_some_and(|(v, _)| v != 0)) {
            return Found::Hit(form, word);
        }
    }
    Found::Miss
}

impl Form {
    /// The printed operands of `word` at `pc`.
    pub(crate) fn operands(&self, word: u32, pc: Addr) -> EmuResult<Ops> {
        extract(self.name, &self.specs, word, pc)
    }

    /// The typed instruction for the word `word` at `pc` (no allocation except for an `Insn::Ext`).
    pub(crate) fn insn(&self, word: u32, pc: Addr) -> EmuResult<Insn> {
        let ops = self.operands(word, pc)?;
        Ok(classify_hinted(self.name, self.len, (self.enc, self.base, self.group), ops.as_slice()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_508_vendor_forms_compile() {
        assert_eq!(all_forms().len(), 508);
    }

    #[test]
    fn a_first_byte_announces_one_length() {
        for first in 0..=255u8 {
            let lens: std::collections::BTreeSet<usize> = all_forms()
                .iter()
                .filter(|f| u32::from(first) & (f.mask >> (8 * (f.len - 1))) == f.value >> (8 * (f.len - 1)))
                .map(|f| f.len)
                .collect();
            assert!(lens.len() <= 1, "first byte {first:#04x} is ambiguous");
            assert_eq!(lens.first().copied().unwrap_or(0), candidate_length(first), "{first:#04x}");
        }
    }

    #[test]
    fn lengths_follow_the_top_three_bits() {
        for first in 0..=255u8 {
            let want = match first >> 5 {
                0..=3 => 3,
                4 => 2,
                _ => 4,
            };
            assert!(matches!(candidate_length(first), 0) || candidate_length(first) == want, "{first:#04x}");
        }
    }
}
