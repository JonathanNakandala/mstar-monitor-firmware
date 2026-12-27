//! The listing parser: `addr: mnemonic operands` per line, as `Listing.__init__` reads it.

use std::collections::HashMap;
use std::fmt;

use crate::forms::Interner;
use crate::text::{Addr, Lines, at, parse_addr, trim};

/// The input cannot be parsed with Python's exact semantics (the caller falls back to the Python parser).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Unsupported {
    /// A byte above 0x7F: Python's Unicode whitespace and `\w` rules are not reproduced here.
    NonAscii,
    /// An address Python accepts that is negative or above `u32::MAX`.
    AddressRange,
    /// More than 4 GiB of text (offsets are `u32`).
    TooLarge,
}

impl fmt::Display for Unsupported {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::NonAscii => "listing has non-ASCII bytes",
            Self::AddressRange => "listing has an address that is negative or above 32 bits",
            Self::TooLarge => "listing is larger than 4 GiB",
        })
    }
}

impl std::error::Error for Unsupported {}

/// A parsed listing as parallel arrays (nops and unparseable lines dropped), in file order.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Parsed {
    /// Address of each instruction.
    pub addr: Vec<u32>,
    /// Masked-form id of each instruction (equal ids = equal Python hash).
    pub ids: Vec<u32>,
    /// Index into [`Parsed::mnemonics`] of each instruction.
    pub mn_ids: Vec<u32>,
    /// The interner's mnemonic table (width prefix dropped), in order of first appearance; `mn_ids` index it.
    pub mnemonics: Vec<String>,
    /// Byte range `[start, end)` of each instruction's stripped operand text in the input (empty range: no operands).
    pub ops_span: Vec<(u32, u32)>,
    /// Number of distinct masked forms the interner holds after this parse.
    pub n_forms: usize,
}

/// What the text of an instruction (after the address) means, memoised per distinct text. Spans are relative to the
/// start of the text, so every line with the same text reuses them.
#[derive(Clone, Copy)]
enum Entry {
    Skip,
    Kept {
        /// The mnemonic after the width prefix.
        mn: (u32, u32),
        /// The stripped operand text.
        ops: (u32, u32),
        /// `(form id, mnemonic id)`, interned when the first line with a valid address uses the text.
        ids: Option<(u32, u32)>,
    },
}

/// Read the text `data[ts..te]` (already stripped): the mnemonic and operand spans, or `Skip` for no mnemonic or a nop.
fn classify(data: &[u8], ts: usize, te: usize) -> Entry {
    let text = at(data, ts, te);
    let word_end = ts + text.iter().position(|b| *b == b' ').unwrap_or(text.len());
    let ms = if matches!(at(data, ts, ts + 3), b"bt." | b"bn." | b"bg.") { ts + 3 } else { ts };
    if skipped(at(data, ms, word_end)) {
        return Entry::Skip;
    }
    let (rs, re) = trim(data, word_end + 1, te.max(word_end + 1));
    Entry::Kept {
        mn: ((ms - ts) as u32, (word_end - ts) as u32),
        ops: ((rs - ts) as u32, (re.max(rs) - ts) as u32),
        ids: None,
    }
}

/// `int(address, 16)` of a line that is otherwise kept: `Ok(None)` when Python would raise and skip the line.
fn address(line: &[u8], colon: usize) -> Result<Option<u32>, Unsupported> {
    match parse_addr(at(line, 0, colon)) {
        Addr::Invalid => Ok(None),
        Addr::OutOfRange => Err(Unsupported::AddressRange),
        Addr::Value(a) => Ok(Some(a)),
    }
}

fn skipped(mn: &[u8]) -> bool {
    mn.is_empty() || mn.starts_with(b"nop")
}

/// Parse `data` with a fresh [`Interner`]. See [`parse_with`].
///
/// # Errors
/// [`Unsupported`] for input whose Python result this code does not reproduce.
pub fn parse(data: &[u8]) -> Result<Parsed, Unsupported> {
    parse_with(data, &mut Interner::default())
}

/// Parse `data`, interning forms into `interner` (share it between the listings that are compared). Same line rules as the Python class: the address is the text before the first `": "`, the mnemonic
/// is the first word of the rest (a `bt.`/`bn.`/`bg.` prefix dropped), lines with no mnemonic, a `nop*` mnemonic or an
/// address `int(x, 16)` rejects are skipped.
///
/// # Errors
/// [`Unsupported`] for input whose Python result this code does not reproduce.
pub fn parse_with(data: &[u8], interner: &mut Interner) -> Result<Parsed, Unsupported> {
    if !data.is_ascii() {
        return Err(Unsupported::NonAscii);
    }
    if u32::try_from(data.len()).is_err() {
        return Err(Unsupported::TooLarge);
    }
    let mut out = Parsed::default();
    let mut cache: HashMap<&[u8], Entry> = HashMap::new();
    for (ls, le) in Lines::new(data) {
        let line = at(data, ls, le);
        let Some(colon) = line.windows(2).position(|w| w == b": ") else { continue };
        let (ts, te) = trim(data, ls + colon + 2, le);
        let Entry::Kept { mn, ops, ids } = cache.entry(at(data, ts, te)).or_insert_with(|| classify(data, ts, te))
        else {
            continue;
        };
        let Some(addr) = address(line, colon)? else { continue };
        let (form, mn_id) = *ids.get_or_insert_with(|| {
            let operands = at(data, ts + ops.0 as usize, ts + ops.1 as usize);
            let list: Vec<&[u8]> =
                if operands.is_empty() { Vec::new() } else { operands.split(|b| *b == b',').collect() };
            interner.intern(at(data, ts + mn.0 as usize, ts + mn.1 as usize), &list)
        });
        out.addr.push(addr);
        out.ids.push(form);
        out.mn_ids.push(mn_id);
        out.ops_span.push(((ts + ops.0 as usize) as u32, (ts + ops.1 as usize) as u32));
    }
    out.n_forms = interner.count();
    out.mnemonics.clone_from(&interner.mnemonics);
    Ok(out)
}
