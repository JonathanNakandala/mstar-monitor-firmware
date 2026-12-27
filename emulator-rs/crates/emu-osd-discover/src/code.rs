//! The application code as instructions: a linear decode of a memory range, a split into functions at the frame
//! prologues, the call counts, and the absolute data addresses the code names (`movhi` plus a displacement).

use emu_aeon_decode::{Insn, Operand, decode};
use emu_core::Addr;
use std::collections::HashMap;

/// One decoded instruction: its address, its mnemonic without the `bn.`/`bg.`/`bt.` prefix, its operands.
#[derive(Clone, Debug)]
pub struct Ins {
    /// Address.
    pub pc: u32,
    /// Length in bytes.
    pub len: u8,
    /// Mnemonic without the encoding prefix (`addi`, `lhz`, `jal`).
    pub op: String,
    /// Operands in vendor order.
    pub ops: Vec<Operand>,
}

impl Ins {
    /// An instruction for a fixture or a pattern test (length 4).
    #[must_use]
    pub fn new(pc: u32, op: &str, ops: Vec<Operand>) -> Self {
        Self { pc, len: 4, op: op.to_owned(), ops }
    }

    /// Operand `i` as a register number.
    #[must_use]
    pub fn reg(&self, i: usize) -> Option<usize> {
        match self.ops.get(i)? {
            Operand::Reg(r) => Some(r.index()),
            _ => None,
        }
    }

    /// Operand `i` as an immediate.
    #[must_use]
    pub fn imm(&self, i: usize) -> Option<i32> {
        match self.ops.get(i)? {
            Operand::Imm(v) => Some(*v),
            _ => None,
        }
    }

    /// Operand `i` as a memory operand `(displacement, base register)`.
    #[must_use]
    pub fn mem(&self, i: usize) -> Option<(i32, usize)> {
        match self.ops.get(i)? {
            Operand::Mem { off, base } => Some((*off, base.index())),
            _ => None,
        }
    }

    /// The branch or call target.
    #[must_use]
    pub fn target(&self) -> Option<u32> {
        self.ops.iter().find_map(|o| if let Operand::Target(t) = o { Some(*t) } else { None })
    }
}

/// A function: a run of instructions from a frame prologue to the next one.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Func {
    /// Entry address.
    pub start: u32,
    /// Index of the first instruction.
    pub first: usize,
    /// Index after the last instruction.
    pub end: usize,
    /// Size in bytes.
    pub bytes: u32,
}

/// Decoded code of one image.
#[derive(Debug, Default)]
pub struct Code {
    /// Instructions in address order.
    pub ins: Vec<Ins>,
    /// Functions in address order.
    pub funcs: Vec<Func>,
    /// Number of `jal` sites per target.
    pub callers: HashMap<u32, u32>,
}

/// Decodes `bytes` (loaded at `base`) front to back; undecodable bytes are skipped one at a time.
#[must_use]
pub fn linear(base: u32, bytes: &[u8]) -> Vec<Ins> {
    let mut out = Vec::with_capacity(bytes.len() / 3);
    let mut i = 0usize;
    while i < bytes.len() {
        let pc = base.wrapping_add(i as u32);
        let end = (i + 4).min(bytes.len());
        match decode(Addr::new(pc), &bytes[i..end]) {
            Ok((Insn::Unknown { .. }, _)) | Err(_) => i += 1,
            Ok((insn, n)) => {
                let m = insn.mnemonic();
                let op = m.split_once('.').map_or(m.as_str(), |(_, o)| o).to_owned();
                out.push(Ins { pc, len: n as u8, op, ops: insn.operands() });
                i += n;
            }
        }
    }
    out
}

fn is_prologue(ins: &[Ins], i: usize) -> bool {
    let a = &ins[i];
    let frame =
        a.op == "addi" && a.reg(0) == Some(1) && a.imm(a.ops.len() - 1).is_some_and(|v| (-0x400..0).contains(&v));
    frame
        && ins[i + 1..(i + 5).min(ins.len())]
            .iter()
            .any(|s| s.op == "sw" && s.reg(1) == Some(9) && s.mem(0).is_some_and(|(_, b)| b == 1))
}

impl Code {
    /// Builds the function list and the call counts of a decoded range.
    #[must_use]
    pub fn new(ins: Vec<Ins>) -> Self {
        let starts: Vec<usize> = (0..ins.len()).filter(|&i| is_prologue(&ins, i)).collect();
        let mut funcs = Vec::with_capacity(starts.len());
        for (k, &s) in starts.iter().enumerate() {
            let end = starts.get(k + 1).copied().unwrap_or(ins.len());
            let bytes = ins.get(end).map_or_else(|| ins[end - 1].pc + 4, |n| n.pc).wrapping_sub(ins[s].pc);
            funcs.push(Func { start: ins[s].pc, first: s, end, bytes });
        }
        let mut callers: HashMap<u32, u32> = HashMap::new();
        for i in ins.iter().filter(|i| i.op == "jal") {
            if let Some(t) = i.target() {
                *callers.entry(t).or_insert(0) += 1;
            }
        }
        Self { ins, funcs, callers }
    }

    /// The instructions of a function.
    #[must_use]
    pub fn body(&self, f: &Func) -> &[Ins] {
        &self.ins[f.first..f.end]
    }

    /// Absolute data addresses named by `movhi rA,H` followed within six instructions by a load, store or `addi` on `rA`,
    /// with the number of such sites (only addresses in `lo..hi`).
    #[must_use]
    pub fn data_refs(&self, lo: u32, hi: u32) -> HashMap<u32, u32> {
        let mut out: HashMap<u32, u32> = HashMap::new();
        let mut seen: HashMap<usize, (u32, usize)> = HashMap::new();
        for (n, i) in self.ins.iter().enumerate() {
            if i.op == "movhi" {
                if let (Some(r), Some(h)) = (i.reg(0), i.imm(1)) {
                    seen.insert(r, ((h as u32) << 16, n));
                }
                continue;
            }
            let hit = i.ops.iter().find_map(|o| match o {
                Operand::Mem { off, base } => Some((*off, base.index())),
                _ => None,
            });
            let hit = hit.or_else(|| {
                (i.op == "addi" && i.ops.len() == 3).then(|| i.reg(1).zip(i.imm(2))).flatten().map(|(b, v)| (v, b))
            });
            let Some((off, base)) = hit else { continue };
            if let Some(&(hi_part, at)) = seen.get(&base) {
                let a = hi_part.wrapping_add(off as u32);
                if n - at <= 6 && (lo..hi).contains(&a) {
                    *out.entry(a).or_insert(0) += 1;
                }
            }
        }
        out
    }
}
