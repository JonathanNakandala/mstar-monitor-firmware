//! The relocation masking of one instruction and the interning of its masked form to a dense `u32` id.
//!
//! One [`Interner`] is shared by every listing of a comparison, so equal ids mean equal forms *across* listings.
//!
//! The masked form of `(mnemonic, operands)` is what `Listing._h` hashes in Python: a tuple of tokens, one per operand.
//! Equal forms get equal ids; ids count up from 0 in order of first appearance. Python's `hash()` is not copied (it is
//! randomised per process); the one place where its *equality* differs from tuple equality is reproduced: `hash(-1) ==
//! hash(-2)` in `CPython`, so a small immediate of `-0x1` and one of `-0x2` are the same hash (see [`small`]).

use std::collections::HashMap;

const MAX_SMALL: u32 = 0xFF;

/// One masked operand token. `Str` covers the raw operand and the mask words `T`, `I` and `K` alike, as in Python
/// where they are all `str` (an operand that is literally `T` is the same token as a masked branch target).
enum Token<'a> {
    Int(i64),
    Str(&'a [u8]),
    /// `("M", offset or "K", register)`: a memory operand, `None` for an offset above 0xFF.
    Mem(Option<i64>, &'a [u8]),
}

/// A hex literal `0x[0-9a-f]+` after an optional `-`: its magnitude when at most `0xFF`, else `None`; `Err` if it is not one.
fn hex_literal(s: &[u8]) -> Result<Option<i64>, ()> {
    let (negative, body) = match s.split_first() {
        Some((b'-', tail)) => (true, tail),
        _ => (false, s),
    };
    let digits = body.strip_prefix(b"0x").ok_or(())?;
    if digits.is_empty() || !digits.iter().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
        return Err(());
    }
    let significant = digits.iter().skip_while(|b| **b == b'0').count();
    if significant > 2 {
        return Ok(None);
    }
    let magnitude = digits.iter().fold(0u32, |acc, b| acc * 16 + char::from(*b).to_digit(16).unwrap_or(0));
    debug_assert!(magnitude <= MAX_SMALL);
    Ok(Some(small(if negative { -i64::from(magnitude) } else { i64::from(magnitude) })))
}

/// `CPython` has `hash(-1) == hash(-2) == -2`, so two forms differing only in `-0x1` against `-0x2` hash alike in Python
/// and are one class there; mapping -1 to -2 keeps the classes identical.
const fn small(v: i64) -> i64 {
    if v == -1 { -2 } else { v }
}

/// `^(j|jal|jr|jalr|bf|bnf|b(eq|ne|gt|ge|lt|le|gtu|geu|ltu|leu)\w*)$` on an ASCII mnemonic.
fn is_branch(mn: &[u8]) -> bool {
    if !mn.iter().all(|b| b.is_ascii_alphanumeric() || *b == b'_') {
        return false;
    }
    matches!(mn, b"j" | b"jal" | b"jr" | b"jalr" | b"bf" | b"bnf")
        || [&b"beq"[..], b"bne", b"bgt", b"bge", b"blt", b"ble"].iter().any(|p| mn.starts_with(p))
}

/// `^(-?0x[0-9a-f]+)\((r\d+)\)$`: the literal and the register.
fn memory_operand(o: &[u8]) -> Option<(&[u8], &[u8])> {
    let inner = o.strip_suffix(b")")?;
    let open = inner.iter().position(|b| *b == b'(')?;
    let (lit, reg) = (inner.get(..open)?, inner.get(open + 1..)?);
    let digits = reg.strip_prefix(b"r")?;
    (!digits.is_empty() && digits.iter().all(u8::is_ascii_digit)).then_some((lit, reg))
}

fn token<'a>(mn: &[u8], o: &'a [u8]) -> Token<'a> {
    if let Some((lit, reg)) = memory_operand(o)
        && let Ok(v) = hex_literal(lit)
    {
        return Token::Mem(v, reg);
    }
    if let Ok(v) = hex_literal(o) {
        return v.map_or(Token::Str(b"I"), Token::Int);
    }
    if is_branch(mn) && !o.is_empty() && o.iter().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
        return Token::Str(b"T");
    }
    Token::Str(o)
}

fn push_len(out: &mut Vec<u8>, s: &[u8]) {
    out.extend_from_slice(&(s.len() as u32).to_le_bytes());
    out.extend_from_slice(s);
}

/// Interner for masked forms and for mnemonics: ids are dense, in order of first appearance, and stable for the
/// lifetime of the interner. Share one between the listings that are compared.
#[derive(Debug, Default)]
pub struct Interner {
    by_key: HashMap<Vec<u8>, u32>,
    mn_ids: HashMap<Vec<u8>, u32>,
    pub(crate) mnemonics: Vec<String>,
    scratch: Vec<u8>,
}

impl Interner {
    /// Number of distinct masked forms interned so far.
    #[must_use]
    pub fn count(&self) -> usize {
        self.by_key.len()
    }

    /// `(form id, mnemonic id)` of an instruction; `ops` are the comma separated operands as written.
    pub(crate) fn intern(&mut self, mn: &[u8], ops: &[&[u8]]) -> (u32, u32) {
        let key = &mut self.scratch;
        key.clear();
        push_len(key, mn);
        key.extend_from_slice(&(ops.len() as u32).to_le_bytes());
        for o in ops {
            match token(mn, o) {
                Token::Int(v) => {
                    key.push(1);
                    key.extend_from_slice(&v.to_le_bytes());
                }
                Token::Str(s) => {
                    key.push(2);
                    push_len(key, s);
                }
                Token::Mem(v, reg) => {
                    key.push(if v.is_some() { 3 } else { 4 });
                    key.extend_from_slice(&v.unwrap_or(0).to_le_bytes());
                    push_len(key, reg);
                }
            }
        }
        let next = self.by_key.len() as u32;
        let form = *self.by_key.entry(key.clone()).or_insert(next);
        let mn_id = if let Some(id) = self.mn_ids.get(mn) {
            *id
        } else {
            let id = self.mnemonics.len() as u32;
            self.mnemonics.push(String::from_utf8_lossy(mn).into_owned());
            self.mn_ids.insert(mn.to_vec(), id);
            id
        };
        (form, mn_id)
    }
}
