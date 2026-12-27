//! Operand specs resolved at table build: bit positions instead of field letters, so decoding an instruction extracts
//! operands with shifts and masks and allocates nothing.

use crate::operand::Operand;
use emu_core::{Addr, EmuError, EmuResult, Reg};

/// The most printed operands of any vendor form (checked when a form is compiled).
pub(crate) const MAX_OPS: usize = 6;

/// The bit places (most significant of the field first) of one named field.
#[derive(Clone, Debug)]
pub(crate) struct Pick {
    name: char,
    /// Maximal runs of adjacent places as `(lowest place, length)`, most significant run first, without the first run.
    runs: Box<[(u8, u8)]>,
    /// The first run as a shift and a mask (zero for a field the form lacks), and the number of runs after it.
    head: (u8, u32),
    width: u32,
}

impl Pick {
    pub(crate) fn new(name: char, places: &[u8]) -> Self {
        let mut runs: Vec<(u8, u8)> = Vec::new();
        for p in places {
            match runs.last_mut() {
                Some((low, len)) if *low == p + 1 => {
                    *low = *p;
                    *len += 1;
                }
                _ => runs.push((*p, 1)),
            }
        }
        let head = runs.first().map_or((0, 0), |(low, len)| (*low, u32::MAX >> (32 - u32::from(*len))));
        let tail = runs.get(1..).unwrap_or(&[]).into();
        Self { name, runs: tail, head, width: places.len() as u32 }
    }

    /// Value and width in bits, or `None` if the form has no such field.
    pub(crate) fn value(&self, word: u32) -> Option<(u32, u32)> {
        if self.width == 0 {
            return None;
        }
        let first = (word >> self.head.0) & self.head.1;
        let v = self.runs.iter().fold(first, |acc, (low, len)| {
            let bits = (word >> low) & (u32::MAX >> (32 - u32::from(*len)));
            acc.wrapping_shl(u32::from(*len)) | bits
        });
        Some((v, self.width))
    }
}

/// A numeric field with its extension and scale.
#[derive(Clone, Debug)]
pub(crate) struct NumSpec {
    pick: Pick,
    signed: bool,
    shift: u32,
}

impl NumSpec {
    pub(crate) fn new(pick: Pick, signed: bool, shift: u32) -> Self {
        Self { pick, signed, shift }
    }
}

/// How one printed operand is built from the instruction word.
#[derive(Clone, Debug)]
pub(crate) enum Spec {
    Reg(Pick),
    Vreg(Pick),
    Tag(char, Pick),
    Imm(NumSpec),
    Target(NumSpec),
    Mem(NumSpec, Pick),
}

/// The decoded operands of one instruction, in a fixed array.
pub(crate) struct Ops {
    buf: [Operand; MAX_OPS],
    len: usize,
}

impl Ops {
    pub(crate) fn as_slice(&self) -> &[Operand] {
        self.buf.get(..self.len).unwrap_or(&[])
    }
}

fn reg(v: u32) -> EmuResult<Reg> {
    Reg::new(u8::try_from(v).map_err(|_| EmuError::BadRegister(u8::MAX))?)
}

fn no_field(form: &str, p: &Pick) -> EmuError {
    EmuError::InvalidImage(format!("{form}: no field {}", p.name))
}

fn value(form: &str, p: &Pick, word: u32) -> EmuResult<u32> {
    p.value(word).map(|(v, _)| v).ok_or_else(|| no_field(form, p))
}

fn number(form: &str, n: &NumSpec, word: u32) -> EmuResult<i32> {
    let (v, width) = n.pick.value(word).ok_or_else(|| no_field(form, &n.pick))?;
    let extended =
        if n.signed && width > 0 && v >> (width - 1) & 1 == 1 { i64::from(v) - (1i64 << width) } else { i64::from(v) };
    i32::try_from(extended << n.shift).map_err(|_| EmuError::InvalidImage(format!("{form}: operand out of range")))
}

/// The printed operands of the instruction `word` at `pc`, for the specs of the form called `form`.
pub(crate) fn extract(form: &str, specs: &[Spec], word: u32, pc: Addr) -> EmuResult<Ops> {
    let mut ops = Ops { buf: [Operand::Imm(0); MAX_OPS], len: 0 };
    for (slot, spec) in ops.buf.iter_mut().zip(specs) {
        *slot = match spec {
            Spec::Reg(p) => Operand::Reg(reg(value(form, p, word)?)?),
            Spec::Vreg(p) => Operand::Vreg(value(form, p, word)? as u8),
            Spec::Tag(lead, p) => Operand::Tag(*lead, value(form, p, word)?),
            Spec::Imm(n) => Operand::Imm(number(form, n, word)?),
            Spec::Target(n) => Operand::Target(pc.get().wrapping_add(number(form, n, word)?.cast_unsigned())),
            Spec::Mem(n, base) => Operand::Mem { off: number(form, n, word)?, base: reg(value(form, base, word)?)? },
        };
        ops.len += 1;
    }
    Ok(ops)
}

/// Operands of the right types and zero values, for finding which group of the decoder accepts a form.
pub(crate) fn dummy(specs: &[Spec]) -> Vec<Operand> {
    let r0 = Reg::new(0).ok();
    specs
        .iter()
        .filter_map(|s| {
            Some(match s {
                Spec::Reg(_) => Operand::Reg(r0?),
                Spec::Vreg(_) => Operand::Vreg(0),
                Spec::Tag(c, _) => Operand::Tag(*c, 0),
                Spec::Imm(_) => Operand::Imm(0),
                Spec::Target(_) => Operand::Target(0),
                Spec::Mem(..) => Operand::Mem { off: 0, base: r0? },
            })
        })
        .collect()
}
