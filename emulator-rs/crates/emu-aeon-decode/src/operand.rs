//! Decoded operands and their rendering in the vendor assembler syntax.

use emu_core::Reg;
use std::fmt;

/// One printed operand of an instruction, already extended, scaled and made absolute where the vendor does so.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Operand {
    /// General-purpose register `rN`.
    Reg(Reg),
    /// Vector register `vN` (the `mv.*` video forms).
    Vreg(u8),
    /// A small tag printed as a letter and a hex number, such as an accumulator `a0x1` or a queue `q0x0`.
    Tag(char, u32),
    /// An immediate or displacement, printed in hex with a sign.
    Imm(i32),
    /// An absolute branch target (instruction address plus the encoded offset), printed in bare hex.
    Target(u32),
    /// A memory operand `off(rN)`.
    Mem {
        /// Byte displacement.
        off: i32,
        /// Base register.
        base: Reg,
    },
}

/// Formats a signed number the way the vendor disassembler does: `0x1f` and `-0x8`.
pub(crate) fn hex_signed(value: i32) -> String {
    if value < 0 { format!("-{:#x}", value.unsigned_abs()) } else { format!("{value:#x}") }
}

impl fmt::Display for Operand {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Reg(r) => write!(f, "r{}", r.index()),
            Self::Vreg(n) => write!(f, "v{n}"),
            Self::Tag(c, n) => write!(f, "{c}{n:#x}"),
            Self::Imm(v) => f.write_str(&hex_signed(*v)),
            Self::Target(t) => write!(f, "{t:x}"),
            Self::Mem { off, base } => write!(f, "{}(r{})", hex_signed(*off), base.index()),
        }
    }
}

/// Renders `mnemonic operands` with the vendor's column layout (mnemonic padded to 10, one space, comma-joined operands).
pub(crate) fn render(mnemonic: &str, ops: &[Operand]) -> String {
    let joined: Vec<String> = ops.iter().map(ToString::to_string).collect();
    format!("{mnemonic:<10} {}", joined.join(",")).trim_end().to_owned()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn signed_hex() {
        assert_eq!(hex_signed(-8), "-0x8");
        assert_eq!(hex_signed(0x7c), "0x7c");
        assert_eq!(hex_signed(i32::MIN), "-0x80000000");
    }

    #[test]
    fn rendering() {
        let r1 = Reg::new(1).unwrap();
        let ops = [Operand::Mem { off: 4, base: r1 }, Operand::Reg(Reg::new(9).unwrap())];
        assert_eq!(render("bn.sw", &ops), "bn.sw      0x4(r1),r9");
        assert_eq!(render("bt.rfe", &[]), "bt.rfe");
    }
}
