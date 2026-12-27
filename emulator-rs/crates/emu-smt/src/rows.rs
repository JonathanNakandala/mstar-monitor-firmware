//! The in-scope rows: the lowered rows that the executor's pure core covers, with the operand roles that connect the
//! sleigh names (`rD`, `rA`, `rB`, immediate field names) to the arguments of `pure::alu`, `alu_rr`, `alu_ri`, `alu_imm`
//! and `holds`, and `eval`, the one generic function that applies the real pure core to any `Word`.

use emu_aeon_decode::{AluImmOp, AluOp, AluRiOp, AluRrOp, Cond};
use emu_aeon_exec::Quirks;
use emu_aeon_exec::pure::{alu, alu_imm, alu_ri, alu_rr, holds};
use emu_aeon_exec::word::{AluOut, Word};

/// An immediate field: declares it as a variable of its field `width` and extends it inside the term.
#[derive(Clone, Copy, Debug)]
pub struct Imm {
    /// Sleigh field name (`simm0_16`, `uimm3_5`, `iK`, ...).
    pub name: &'static str,
    /// Field width in bits.
    pub width: u32,
    /// Sign extended (true) or zero extended (false) to 32 bits.
    pub signed: bool,
}

/// Which pure function a row calls.
#[derive(Clone, Copy, Debug)]
pub enum Kind {
    /// `alu(op, rA, rB, CY)`.
    Rrr(AluOp),
    /// `alu_rr(op, rD, rA)`.
    Rr(AluRrOp),
    /// `alu_ri(op, rD, imm)`.
    Ri(AluRiOp),
    /// `alu_imm(op, rA, imm, CY)`.
    Imm(AluImmOp),
    /// `holds(cond, rD, rA)`, or `holds(cond, rD, imm)` when the row has an immediate (the sleigh compare puts the
    /// executor's first operand in the `rD` slot).
    Cmp(Cond),
}

/// One row of `coverage.tsv` in scope.
#[derive(Clone, Copy, Debug)]
pub struct Row {
    /// Repo mnemonic (`bn.add`).
    pub name: &'static str,
    /// The pure function.
    pub kind: Kind,
    /// Immediate field, if any.
    pub imm: Option<Imm>,
    /// 32-bit register inputs the sleigh term declares.
    pub regs: &'static [&'static str],
    /// 1-bit flag inputs the sleigh term declares.
    pub flags: &'static [&'static str],
}

const fn imm(name: &'static str, width: u32, signed: bool) -> Imm {
    Imm { name, width, signed }
}
const fn rrr(name: &'static str, op: AluOp, flags: &'static [&'static str]) -> Row {
    Row { name, kind: Kind::Rrr(op), imm: None, regs: &["rA", "rB"], flags }
}
const fn rr(name: &'static str, op: AluRrOp, regs: &'static [&'static str]) -> Row {
    Row { name, kind: Kind::Rr(op), imm: None, regs, flags: &[] }
}
const fn ri(name: &'static str, op: AluRiOp, regs: &'static [&'static str], i: Option<Imm>) -> Row {
    Row { name, kind: Kind::Ri(op), imm: i, regs, flags: &[] }
}
const fn ai(name: &'static str, op: AluImmOp, i: Option<Imm>, flags: &'static [&'static str]) -> Row {
    Row { name, kind: Kind::Imm(op), imm: i, regs: &["rA"], flags }
}
const fn cmp(name: &'static str, c: Cond, i: Option<Imm>) -> Row {
    let regs: &'static [&'static str] = if i.is_some() { &["rD"] } else { &["rA", "rD"] };
    Row { name, kind: Kind::Cmp(c), imm: i, regs, flags: &[] }
}

const S5: Option<Imm> = Some(imm("simm0_5", 5, true));
const S8: Option<Imm> = Some(imm("simm0_8", 8, true));
const S16: Option<Imm> = Some(imm("simm0_16", 16, true));
const U16: Option<Imm> = Some(imm("uimm0_16", 16, false));
const SH: Option<Imm> = Some(imm("uimm3_5", 5, false));
const K8: Option<Imm> = Some(imm("iK", 8, false));
const C8: Option<Imm> = Some(imm("simm5_8", 8, true));
const C16: Option<Imm> = Some(imm("simm5_16", 16, true));

/// All in-scope rows.
pub static ROWS: &[Row] = &[
    rrr("bn.add", AluOp::Add, &[]),
    rrr("bn.sub", AluOp::Sub, &[]),
    rrr("bn.subb", AluOp::Subb, &["CY"]),
    rrr("bn.addc", AluOp::Addc, &["CY"]),
    rrr("bn.mul", AluOp::Mul, &[]),
    rrr("bn.mulu", AluOp::Mulu, &[]),
    rrr("bn.div", AluOp::Div, &[]),
    rrr("bn.divu", AluOp::Divu, &[]),
    rrr("bn.and", AluOp::And, &[]),
    rrr("bn.or", AluOp::Or, &[]),
    rrr("bn.xor", AluOp::Xor, &[]),
    rrr("bn.nand", AluOp::Nand, &[]),
    rrr("bn.sll", AluOp::Sll, &[]),
    rrr("bn.srl", AluOp::Srl, &[]),
    rrr("bn.sra", AluOp::Sra, &[]),
    rrr("bn.ror", AluOp::Ror, &[]),
    rr("bt.mov", AluRrOp::Mov, &["rA"]),
    rr("bt.add", AluRrOp::Add, &["rA", "rD"]),
    rr("bn.extbz", AluRrOp::Extbz, &["rA"]),
    rr("bn.extbs", AluRrOp::Extbs, &["rA"]),
    rr("bn.exthz", AluRrOp::Exthz, &["rA"]),
    rr("bn.exths", AluRrOp::Exths, &["rA"]),
    rr("bn.ff1", AluRrOp::Ff1, &["rA"]),
    rr("bn.clz", AluRrOp::Clz, &["rA"]),
    ri("bt.movi", AluRiOp::Movi, &[], S5),
    ri("bt.addi", AluRiOp::Addi, &["rD"], S5),
    ri("bt.movhi", AluRiOp::Movhi, &[], Some(imm("uimm0_5", 5, false))),
    ri("bn.movhi", AluRiOp::Movhi, &[], Some(imm("iK13", 13, false))),
    ri("bg.movhi", AluRiOp::Movhi, &[], Some(imm("uimm5_16", 16, false))),
    ai("bn.addi", AluImmOp::Addi, S8, &[]),
    ai("bn.andi", AluImmOp::Andi, K8, &[]),
    ai("bn.ori", AluImmOp::Ori, K8, &[]),
    ai("bn.xori", AluImmOp::Xori, S8, &[]),
    ai("bn.slli", AluImmOp::Slli, SH, &[]),
    ai("bn.srli", AluImmOp::Srli, SH, &[]),
    ai("bn.srai", AluImmOp::Srai, SH, &[]),
    ai("bn.rori", AluImmOp::Rori, SH, &[]),
    ai("bg.addi", AluImmOp::Addi, S16, &[]),
    ai("bg.addic", AluImmOp::Addic, S16, &["CY"]),
    ai("bg.andi", AluImmOp::Andi, U16, &[]),
    ai("bg.ori", AluImmOp::Ori, U16, &[]),
    ai("bg.xori", AluImmOp::Xori, S16, &[]),
    ai("bg.muli", AluImmOp::Muli, S16, &[]),
    cmp("bn.sfeq", Cond::Eq, None),
    cmp("bn.sfne", Cond::Ne, None),
    cmp("bn.sfles", Cond::Les, None),
    cmp("bn.sfleu", Cond::Leu, None),
    cmp("bn.sfgts", Cond::Gts, None),
    cmp("bn.sfgtu", Cond::Gtu, None),
    cmp("bn.sfeqi", Cond::Eq, C8),
    cmp("bn.sfnei", Cond::Ne, C8),
    cmp("bn.sflesi", Cond::Les, C8),
    cmp("bn.sfleui", Cond::Leu, C8),
    cmp("bn.sfgtsi", Cond::Gts, C8),
    cmp("bn.sfgtui", Cond::Gtu, C8),
    cmp("bg.sfeqi", Cond::Eq, C16),
    cmp("bg.sfnei", Cond::Ne, C16),
    cmp("bg.sflesi", Cond::Les, C16),
    cmp("bg.sfleui", Cond::Leu, C16),
    cmp("bg.sfgtsi", Cond::Gts, C16),
    cmp("bg.sfgtui", Cond::Gtu, C16),
];

impl Row {
    /// File stem (`bn_add`), the convention.
    #[must_use]
    pub fn id(&self) -> String {
        self.name.replace('.', "_")
    }

    /// Division rows carry the precondition "divisor != 0" (the executor checks it in `exec` before calling `alu`).
    #[must_use]
    pub fn has_pre(&self) -> bool {
        matches!(self.kind, Kind::Rrr(AluOp::Div | AluOp::Divu))
    }
}

/// The row with this id or mnemonic (`bn_add` or `bn.add`).
#[must_use]
pub fn find(id: &str) -> Option<&'static Row> {
    let key = id.replace('.', "_");
    ROWS.iter().find(|r| r.id() == key)
}

/// Source of the symbolic or concrete inputs of a row.
pub trait Env<W: Word> {
    /// A 32-bit register input by sleigh name (`rD`, `rA`, `rB`).
    fn reg(&self, name: &str) -> W;
    /// A one-bit flag input (`CY`, `F`, `OV`).
    fn flag(&self, name: &str) -> W::Bit;
    /// An immediate field, already extended to 32 bits as the sleigh term extends it.
    fn imm(&self, field: &Imm) -> W;
}

/// What a row writes; `None` means "not written".
pub struct RowOut<W: Word> {
    /// The destination register value (not for compares).
    pub rd: Option<W>,
    /// New carry flag.
    pub cy: Option<W::Bit>,
    /// New overflow flag.
    pub ov: Option<W::Bit>,
    /// New compare flag (compare rows).
    pub f: Option<W::Bit>,
    /// New multiply high SPR value.
    pub mul_high: Option<W>,
}

impl<W: Word> From<AluOut<W>> for RowOut<W> {
    fn from(a: AluOut<W>) -> Self {
        Self { rd: Some(a.result), cy: a.cy, ov: a.ov, f: None, mul_high: a.mul_high }
    }
}

/// Runs the row's pure function over `env`. `None` only for operations without semantics (`fl1`; no row uses it).
pub fn eval<W: Word, E: Env<W>>(row: &Row, env: &E, q: &Quirks) -> Option<RowOut<W>> {
    let reg = |n: &str| if row.regs.contains(&n) { env.reg(n) } else { W::lit(0) };
    let k = || row.imm.map_or_else(|| W::lit(0), |i| env.imm(&i));
    match row.kind {
        Kind::Rrr(op) => Some(alu(op, reg("rA"), reg("rB"), env.flag("CY"), q).into()),
        Kind::Rr(op) => alu_rr(op, reg("rD"), reg("rA")).map(Into::into),
        Kind::Ri(op) => Some(alu_ri(op, reg("rD"), k()).into()),
        Kind::Imm(op) => Some(alu_imm(op, reg("rA"), k(), env.flag("CY")).into()),
        Kind::Cmp(c) => {
            let b = if row.imm.is_some() { k() } else { reg("rA") };
            Some(RowOut { rd: None, cy: None, ov: None, f: Some(holds(c, reg("rD"), b)), mul_high: None })
        }
    }
}
