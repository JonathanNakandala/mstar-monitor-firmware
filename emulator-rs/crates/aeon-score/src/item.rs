//! The instruction list the scorer works on: one [`Item`] per instruction, whatever the input was (bytes of an image or
//! object, or an `aeon-mc dis` listing). Decoding bytes uses the Rust decoder, the same tables as the executor.

use emu_aeon_decode::{Insn, Operand, decode};
use emu_core::Addr;

/// One operand.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Op {
    /// General register.
    Reg(u8),
    /// Immediate.
    Imm(i64),
    /// Absolute branch or jump target.
    Target(u32),
    /// `off(base)`.
    Mem {
        /// Byte displacement.
        off: i64,
        /// Base register.
        base: u8,
    },
    /// Any other operand (vector register, accumulator tag), kept as text.
    Other(String),
}

/// One instruction.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Item {
    /// Address.
    pub addr: u32,
    /// Length in bytes.
    pub len: u8,
    /// Vendor mnemonic (`.word` for undecodable bytes).
    pub mnemonic: String,
    /// Operands in vendor order.
    pub ops: Vec<Op>,
    /// A relocation applies to this instruction: its immediate is symbolic, not a number.
    pub symbolic: bool,
}

impl Item {
    /// The operand shape code the confidence data uses (`r,r,i`, `r,i(r)`, `i(r),r`, `r,i,target`).
    #[must_use]
    pub fn shape(&self) -> String {
        let parts: Vec<&str> = self
            .ops
            .iter()
            .map(|o| match o {
                Op::Reg(_) => "r",
                Op::Imm(_) => "i",
                Op::Target(_) => "target",
                Op::Mem { .. } => "i(r)",
                Op::Other(_) => "other",
            })
            .collect();
        parts.join(",")
    }

    /// The part of the mnemonic after the encoding prefix (`addi` of `bn.addi`).
    #[must_use]
    pub fn base(&self) -> &str {
        self.mnemonic.split_once('.').map_or(self.mnemonic.as_str(), |(_, b)| b)
    }
}

fn convert(op: &Operand) -> Op {
    match op {
        Operand::Reg(r) => Op::Reg(r.index() as u8),
        Operand::Imm(v) => Op::Imm(i64::from(*v)),
        Operand::Target(t) => Op::Target(*t),
        Operand::Mem { off, base } => Op::Mem { off: i64::from(*off), base: base.index() as u8 },
        other => Op::Other(other.to_string()),
    }
}

fn item(addr: u32, len: usize, insn: &Insn) -> Item {
    let ops = match insn {
        Insn::Unknown { .. } => Vec::new(),
        _ => insn.operands().iter().map(convert).collect(),
    };
    Item { addr, len: len as u8, mnemonic: insn.mnemonic(), ops, symbolic: false }
}

/// Decode `bytes` loaded at `base`. Undecodable bytes and a truncated tail become `.word` items (tier T4 later), so
/// nothing is skipped silently.
#[must_use]
pub fn decode_bytes(base: u32, bytes: &[u8]) -> Vec<Item> {
    let mut out = Vec::new();
    let mut off = 0usize;
    while off < bytes.len() {
        let addr = base.wrapping_add(off as u32);
        let rest = bytes.get(off..).unwrap_or(&[]);
        let decoded = decode(Addr::new(addr), rest).ok();
        let step = decoded.as_ref().map_or(1, |(_, len)| *len);
        out.push(match decoded {
            Some((insn, len)) => item(addr, len, &insn),
            None => Item { addr, len: 1, mnemonic: ".word".to_owned(), ops: Vec::new(), symbolic: false },
        });
        off += step.max(1);
    }
    out
}
