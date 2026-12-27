//! Test-only reference decoder: the text-pattern operand extraction and the group chain as they were before the
//! table-driven decoder. It re-reads each form's pattern and spec text on every call, allocates freely and tries
//! every group in order, so it shares nothing with the fast path except form matching (`form::find`).
//! The differential tests compare the two over the whole decode space.

use crate::form::{Found, find};
use crate::groups::classify;
use crate::insn::Insn;
use crate::operand::Operand;
use emu_core::{Addr, EmuError, EmuResult, Reg};

/// The places (most significant first) of a pattern letter.
fn places(pattern: &str, letter: char) -> Vec<u32> {
    let bits = pattern.len() as u32;
    pattern.chars().enumerate().filter(|(_, c)| *c == letter).map(|(i, _)| bits - 1 - i as u32).collect()
}

fn field(pattern: &str, letter: char, word: u32) -> EmuResult<(u32, u32)> {
    let p = places(pattern, letter);
    if p.is_empty() {
        return Err(EmuError::InvalidImage(format!("no field {letter}")));
    }
    Ok((p.iter().fold(0u32, |acc, b| acc << 1 | (word >> b) & 1), p.len() as u32))
}

fn reg(v: u32) -> EmuResult<Reg> {
    Reg::new(u8::try_from(v).map_err(|_| EmuError::BadRegister(u8::MAX))?)
}

fn number(pattern: &str, spec: &str, word: u32) -> EmuResult<i32> {
    let c: Vec<char> = spec.chars().skip(1).collect();
    let (v, width) = field(pattern, c[0], word)?;
    let signed = c[1] == 's';
    let shift = c[2].to_digit(10).unwrap_or(0);
    let ext = if signed && v >> (width - 1) & 1 == 1 { i64::from(v) - (1i64 << width) } else { i64::from(v) };
    i32::try_from(ext << shift).map_err(|_| EmuError::InvalidImage("operand out of range".to_owned()))
}

fn operand(pattern: &str, spec: &str, word: u32, pc: Addr) -> EmuResult<Operand> {
    let lead = spec.chars().next().unwrap_or(' ');
    let letter = spec.chars().nth(1).unwrap_or(' ');
    Ok(match lead {
        'r' => Operand::Reg(reg(field(pattern, letter, word)?.0)?),
        'v' => Operand::Vreg(field(pattern, letter, word)?.0 as u8),
        'a' | 'q' => Operand::Tag(lead, field(pattern, letter, word)?.0),
        'i' => Operand::Imm(number(pattern, spec, word)?),
        't' => Operand::Target(pc.get().wrapping_add(number(pattern, spec, word)?.cast_unsigned())),
        _ => Operand::Mem { off: number(pattern, spec, word)?, base: reg(field(pattern, 'A', word)?.0)? },
    })
}

/// Same contract as [`crate::decode`].
pub(crate) fn decode(pc: Addr, bytes: &[u8]) -> EmuResult<(Insn, usize)> {
    match find(bytes) {
        Found::Hit(f, word) => {
            let (_, pattern, spec) = f.row;
            let ops: Vec<Operand> = if spec.is_empty() {
                Vec::new()
            } else {
                spec.split(',').map(|s| operand(pattern, s, word, pc)).collect::<EmuResult<_>>()?
            };
            Ok((classify(f.name, f.len, &ops), f.len))
        }
        Found::Short => Err(EmuError::InvalidArgument("short".to_owned())),
        Found::Miss => {
            let raw = (0..4).fold(0u32, |acc, i| acc << 8 | u32::from(bytes.get(i).copied().unwrap_or(0)));
            Ok((Insn::Unknown { raw }, 1))
        }
    }
}
