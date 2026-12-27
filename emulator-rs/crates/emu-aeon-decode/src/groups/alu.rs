//! Integer arithmetic, logic, shifts, extensions and moves.

use crate::insn::Enc;
use crate::macros::named_enum;
use crate::operand::Operand;
use emu_core::Reg;

named_enum! {
    /// Three-register operations `rd = ra op rb`.
    pub enum AluOp {
        Add = "add", Sub = "sub", Subb = "subb", Addc = "addc", Mul = "mul", Mulu = "mulu", Div = "div",
        Divu = "divu", And = "and", Or = "or", Xor = "xor", Nand = "nand", Sll = "sll", Srl = "srl",
        Sra = "sra", Ror = "ror",
    }
}

named_enum! {
    /// Register-immediate operations `rd = ra op imm`.
    pub enum AluImmOp {
        Addi = "addi", Andi = "andi", Ori = "ori", Xori = "xori", Muli = "muli", Addic = "addic",
        Slli = "slli", Srli = "srli", Srai = "srai", Rori = "rori",
    }
}

named_enum! {
    /// Two-register operations (`bt.mov rd,ra`, `bt.add rd,ra` meaning `rd += ra`, extensions, bit scans).
    pub enum AluRrOp {
        Mov = "mov", Add = "add", Extbz = "extbz", Extbs = "extbs", Exthz = "exthz", Exths = "exths",
        Ff1 = "ff1", Fl1 = "fl1", Clz = "clz",
    }
}

named_enum! {
    /// Register-immediate operations on one register (`bt.addi rd,imm` meaning `rd += imm`; `movhi` loads `imm << 16`).
    pub enum AluRiOp { Movi = "movi", Addi = "addi", Movhi = "movhi" }
}

/// A register or an immediate source of a conditional move.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Src {
    /// A register.
    Reg(Reg),
    /// A signed immediate.
    Imm(i32),
}

/// An arithmetic or logic instruction.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum AluInsn {
    /// `rd = ra op rb`.
    Rrr {
        /// Encoding.
        enc: Enc,
        /// Operation.
        op: AluOp,
        /// Destination.
        rd: Reg,
        /// First source.
        ra: Reg,
        /// Second source.
        rb: Reg,
    },
    /// `rd = ra op imm` (unsigned fields are zero extended, so `imm` is the value to use).
    Rri {
        /// Encoding.
        enc: Enc,
        /// Operation.
        op: AluImmOp,
        /// Destination.
        rd: Reg,
        /// Source.
        ra: Reg,
        /// Immediate.
        imm: i32,
    },
    /// Two-register forms.
    Rr {
        /// Encoding.
        enc: Enc,
        /// Operation.
        op: AluRrOp,
        /// Destination (and first source for `Add`).
        rd: Reg,
        /// Source.
        ra: Reg,
    },
    /// One register and an immediate.
    Ri {
        /// Encoding.
        enc: Enc,
        /// Operation.
        op: AluRiOp,
        /// Destination (and source for `Addi`).
        rd: Reg,
        /// Immediate (for `Movhi` the unshifted 16-bit or narrower field).
        imm: i32,
    },
    /// `rd = flag ? a : b` where the vendor operand order is `rd,a,b` [I: from SLEIGH `cmov`, flag set selects `ra`].
    Cmov {
        /// Encoding (always `Medium` in the vendor table).
        enc: Enc,
        /// Destination.
        rd: Reg,
        /// Value taken when the flag is set.
        a: Src,
        /// Value taken when the flag is clear.
        b: Src,
    },
}

fn src(op: &Operand) -> Option<Src> {
    match op {
        Operand::Reg(r) => Some(Src::Reg(*r)),
        Operand::Imm(i) => Some(Src::Imm(*i)),
        _ => None,
    }
}

pub(super) fn decode(enc: Enc, base: &str, ops: &[Operand]) -> Option<AluInsn> {
    use Operand::{Imm, Reg};
    match ops {
        [Reg(rd), Reg(ra), Reg(rb)] => {
            if base == "cmov" {
                return Some(AluInsn::Cmov { enc, rd: *rd, a: Src::Reg(*ra), b: Src::Reg(*rb) });
            }
            AluOp::from_name(base).map(|op| AluInsn::Rrr { enc, op, rd: *rd, ra: *ra, rb: *rb })
        }
        [Reg(rd), Reg(ra), Imm(imm)] if base == "cmovri" => {
            Some(AluInsn::Cmov { enc, rd: *rd, a: Src::Reg(*ra), b: Src::Imm(*imm) })
        }
        [Reg(rd), a, b] if base == "cmovir" || base == "cmovii" => {
            Some(AluInsn::Cmov { enc, rd: *rd, a: src(a)?, b: src(b)? })
        }
        [Reg(rd), Reg(ra), Imm(imm)] => {
            AluImmOp::from_name(base).map(|op| AluInsn::Rri { enc, op, rd: *rd, ra: *ra, imm: *imm })
        }
        [Reg(rd), Reg(ra)] => AluRrOp::from_name(base).map(|op| AluInsn::Rr { enc, op, rd: *rd, ra: *ra }),
        [Reg(rd), Imm(imm)] => AluRiOp::from_name(base).map(|op| AluInsn::Ri { enc, op, rd: *rd, imm: *imm }),
        _ => None,
    }
}

impl AluInsn {
    /// The encoding.
    #[must_use]
    pub fn enc(&self) -> Enc {
        match self {
            Self::Rrr { enc, .. }
            | Self::Rri { enc, .. }
            | Self::Rr { enc, .. }
            | Self::Ri { enc, .. }
            | Self::Cmov { enc, .. } => *enc,
        }
    }

    /// The vendor mnemonic.
    #[must_use]
    pub fn mnemonic(&self) -> String {
        let base = match self {
            Self::Rrr { op, .. } => op.name(),
            Self::Rri { op, .. } => op.name(),
            Self::Rr { op, .. } => op.name(),
            Self::Ri { op, .. } => op.name(),
            Self::Cmov { a, b, .. } => match (a, b) {
                (Src::Reg(_), Src::Reg(_)) => "cmov",
                (Src::Reg(_), Src::Imm(_)) => "cmovri",
                (Src::Imm(_), Src::Reg(_)) => "cmovir",
                (Src::Imm(_), Src::Imm(_)) => "cmovii",
            },
        };
        format!("{}.{base}", self.enc().prefix())
    }

    /// The printed operands.
    #[must_use]
    pub fn operands(&self) -> Vec<Operand> {
        let s = |s: &Src| match s {
            Src::Reg(r) => Operand::Reg(*r),
            Src::Imm(i) => Operand::Imm(*i),
        };
        match self {
            Self::Rrr { rd, ra, rb, .. } => vec![Operand::Reg(*rd), Operand::Reg(*ra), Operand::Reg(*rb)],
            Self::Rri { rd, ra, imm, .. } => vec![Operand::Reg(*rd), Operand::Reg(*ra), Operand::Imm(*imm)],
            Self::Rr { rd, ra, .. } => vec![Operand::Reg(*rd), Operand::Reg(*ra)],
            Self::Ri { rd, imm, .. } => vec![Operand::Reg(*rd), Operand::Imm(*imm)],
            Self::Cmov { rd, a, b, .. } => vec![Operand::Reg(*rd), s(a), s(b)],
        }
    }
}
