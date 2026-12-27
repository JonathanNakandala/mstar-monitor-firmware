//! A disassembly listing as a vector of instructions. Two line forms are read: the repository listings
//! (`21c149: bg.jal     21cddb`) and `emu decode` output (`0x0021c149  c8800100  bg.jal  21cddb`).

/// One instruction.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Insn {
    /// Run-time address.
    pub addr: u32,
    /// Mnemonic without the width prefix (`jal`, `ori`, `movi`).
    pub op: String,
    /// Operands, comma separated, no spaces.
    pub args: Vec<String>,
}

fn parse_hex(s: &str) -> Option<u32> {
    u32::from_str_radix(s.trim_start_matches("0x"), 16).ok()
}

/// Parse a listing; lines that are not instructions are skipped.
#[must_use]
pub fn parse(text: &str) -> Vec<Insn> {
    let mut out = Vec::new();
    for line in text.lines() {
        let mut it = line.split_whitespace();
        let Some(first) = it.next() else { continue };
        let rest: Vec<&str> = it.collect();
        let (addr, tail): (u32, &[&str]) = if let Some(a) = first.strip_suffix(':') {
            let Some(a) = parse_hex(a) else { continue };
            (a, rest.as_slice())
        } else if first.starts_with("0x") {
            let Some(a) = parse_hex(first) else { continue };
            (a, rest.get(1..).unwrap_or(&[]))
        } else {
            continue;
        };
        let Some(mn) = tail.first() else { continue };
        let op = mn.split_once('.').map_or(*mn, |(_, o)| o).to_string();
        let args = tail.get(1).map(|s| s.split(',').map(str::to_string).collect()).unwrap_or_default();
        out.push(Insn { addr, op, args });
    }
    out
}

/// A numeric operand (`0x14`, `-0x4f52`, `20`) as i64.
#[must_use]
pub fn imm(s: &str) -> Option<i64> {
    let (neg, body) = s.strip_prefix('-').map_or((false, s), |b| (true, b));
    let v = body.strip_prefix("0x").map_or_else(|| body.parse::<i64>().ok(), |h| i64::from_str_radix(h, 16).ok())?;
    Some(if neg { -v } else { v })
}

impl Insn {
    /// The operand at `i`.
    #[must_use]
    pub fn arg(&self, i: usize) -> Option<&str> {
        self.args.get(i).map(String::as_str)
    }

    /// `(register, constant)` when this instruction loads a constant into a register (`movi rD,K`, `ori rD,r0,K`,
    /// `addi rD,r0,K`).
    #[must_use]
    pub fn const_load(&self) -> Option<(&str, i64)> {
        match self.op.as_str() {
            "movi" => Some((self.arg(0)?, imm(self.arg(1)?)?)),
            "ori" | "addi" if self.arg(1)? == "r0" => Some((self.arg(0)?, imm(self.arg(2)?)?)),
            _ => None,
        }
    }

    /// The target of a `jal`.
    #[must_use]
    pub fn jal_target(&self) -> Option<u32> {
        (self.op == "jal").then(|| parse_hex(self.arg(0)?)).flatten()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_both_forms() {
        let a = parse("21c149: bg.jal     21cddb\n21c14d: bt.movi    r3,0x0\nnot a line\n");
        assert_eq!(a.len(), 2);
        assert_eq!(a.first().and_then(Insn::jal_target), Some(0x21_cddb));
        let b = parse("0x0021f248  c8800100  bg.ori     r4,r0,0x100\n");
        assert_eq!(b.first().and_then(Insn::const_load), Some(("r4", 0x100)));
        assert_eq!(imm("-0x10"), Some(-16));
        assert_eq!(imm("zz"), None);
    }
}
