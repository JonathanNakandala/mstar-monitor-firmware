//! Instruction text (`aeon-mc dis` output: `hex<TAB>text`, or bare `text`) to [`Item`]s. Text that cannot be parsed
//! becomes a `.word` item, never a skipped line.

use crate::item::{Item, Op};

fn number(text: &str) -> Option<i64> {
    let (neg, rest) = text.strip_prefix('-').map_or((false, text), |r| (true, r));
    let v = i64::from_str_radix(rest.strip_prefix("0x")?, 16).ok()?;
    Some(if neg { -v } else { v })
}

fn reg(text: &str) -> Option<u8> {
    text.strip_prefix('r')?.parse().ok().filter(|n| *n < 32)
}

fn is_branch(base: &str) -> bool {
    matches!(base, "j" | "jal" | "bf" | "bnf")
        || (base.starts_with('b') && base.as_bytes().get(1).is_some_and(|c| b"engl".contains(c)))
}

fn operand(text: &str, target: bool) -> Op {
    if let Some(r) = reg(text) {
        return Op::Reg(r);
    }
    if let Some((off, rest)) = text.split_once('(')
        && let (Some(off), Some(base)) = (number(off), rest.strip_suffix(')').and_then(reg))
    {
        return Op::Mem { off, base };
    }
    match number(text) {
        Some(v) if target => u32::try_from(v).map_or_else(|_| Op::Other(text.to_owned()), Op::Target),
        Some(v) => Op::Imm(v),
        None => Op::Other(text.to_owned()),
    }
}

fn length(mnemonic: &str, hex: Option<&str>) -> u8 {
    match (hex.map(str::len), mnemonic.get(..3)) {
        (Some(n), _) if n % 2 == 0 && (1..=8).contains(&n) => (n / 2) as u8,
        (_, Some("bt.")) => 2,
        (_, Some("bn.")) => 3,
        _ => 4,
    }
}

/// Parse one line of instruction text at `addr`. `None` for a blank line or a comment.
#[must_use]
pub fn parse_line(addr: u32, line: &str) -> Option<Item> {
    let line = line.split('#').next().unwrap_or("").trim();
    if line.is_empty() {
        return None;
    }
    let (hex, text) = match line.split_once('\t') {
        Some((h, t)) if h.bytes().all(|b| b.is_ascii_hexdigit()) => (Some(h), t.trim()),
        _ => (None, line),
    };
    let (mnemonic, rest) = text.split_once(char::is_whitespace).unwrap_or((text, ""));
    let base = mnemonic.split_once('.').map_or(mnemonic, |(_, b)| b);
    let ops: Vec<&str> = rest.split(',').map(str::trim).filter(|s| !s.is_empty()).collect();
    let last = ops.len().saturating_sub(1);
    let parsed: Vec<Op> = ops.iter().enumerate().map(|(i, o)| operand(o, i == last && is_branch(base))).collect();
    let bad = mnemonic.starts_with('.') || parsed.iter().any(|o| matches!(o, Op::Other(_)));
    let mnemonic = if mnemonic.starts_with('.') { ".word" } else { mnemonic };
    Some(Item {
        addr,
        len: length(mnemonic, hex),
        mnemonic: mnemonic.to_owned(),
        ops: parsed,
        symbolic: bad && !mnemonic.starts_with('.'),
    })
}

/// Parse a whole listing starting at `base`.
#[must_use]
pub fn parse(base: u32, text: &str) -> Vec<Item> {
    let mut out: Vec<Item> = Vec::new();
    let mut addr = base;
    for line in text.lines() {
        if let Some(it) = parse_line(addr, line) {
            addr = addr.wrapping_add(u32::from(it.len));
            out.push(it);
        }
    }
    out
}
