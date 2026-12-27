//! The application's bytes with their closed spans, and what single instructions mean for the search.

use emu_aeon_decode::{AluImmOp, AluInsn, AluRiOp, BranchInsn, Insn, Operand, SysInsn, SysOp, decode};
use emu_core::Addr;

const STACK: usize = 1;
const LINK: usize = 9;
/// The largest frame that counts as a stack set-up.
const MAX_FRAME: i32 = 0x4000;
/// How many instructions a trial reads before it gives up.
const TRIAL: usize = 1000;

/// What an instruction does to the flow of control. Targets are offsets as the decoder gives them (they may lie outside).
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum Flow {
    Next,
    Branch(u32),
    Jump(u32),
    Call(u32),
    CallReg,
    /// A jump to a register that is not the return address.
    JumpReg,
    Return,
}

/// An application and the spans of it that stay closed.
pub struct Program<'a> {
    app: &'a [u8],
    closed: Vec<(usize, usize)>,
}

impl<'a> Program<'a> {
    /// `closed` holds `[start, end)` spans in any order.
    #[must_use]
    pub fn new(app: &'a [u8], closed: &[(usize, usize)]) -> Self {
        let mut closed: Vec<_> = closed.iter().copied().filter(|(a, b)| a < b).collect();
        closed.sort_unstable();
        Self { app, closed }
    }

    /// Length of the application.
    #[must_use]
    pub fn len(&self) -> usize {
        self.app.len()
    }

    /// True for an application without bytes.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.app.is_empty()
    }

    /// True if `[start, end)` touches a closed span.
    #[must_use]
    pub fn is_closed(&self, start: usize, end: usize) -> bool {
        self.closed.iter().any(|&(a, b)| start < b && a < end)
    }

    /// The byte at `at`, unless it is closed or outside.
    pub(crate) fn byte(&self, at: usize) -> Option<u8> {
        if self.is_closed(at, at + 1) { None } else { self.app.get(at).copied() }
    }

    /// The little-endian word at `at` (data is little endian, instructions are big endian).
    pub(crate) fn word(&self, at: usize) -> Option<u32> {
        let bytes = self.app.get(at..at.checked_add(4)?)?;
        if self.is_closed(at, at + 4) { None } else { bytes.try_into().ok().map(u32::from_le_bytes) }
    }

    /// The instruction at `at` with its length; `None` for closed, undecodable or missing bytes.
    pub(crate) fn insn(&self, at: usize) -> Option<(Insn, usize)> {
        let (insn, len) = decode(Addr::new(u32::try_from(at).ok()?), self.app.get(at..)?).ok()?;
        if matches!(insn, Insn::Unknown { .. }) || self.is_closed(at, at + len) { None } else { Some((insn, len)) }
    }

    /// An address inside the open part of the application.
    pub(crate) fn inside(&self, target: u32) -> Option<usize> {
        let at = target as usize;
        (at < self.app.len() && !self.is_closed(at, at + 1)).then_some(at)
    }

    /// An address inside a closed part of the application.
    pub(crate) fn inside_closed(&self, target: u32) -> Option<usize> {
        let at = target as usize;
        (at < self.app.len() && self.is_closed(at, at + 1)).then_some(at)
    }

    /// True if the code at `at` begins by making room on the stack.
    pub(crate) fn sets_up_stack(&self, at: usize) -> bool {
        self.insn(at).is_some_and(|(i, _)| frame(&i).is_some_and(|n| (4..=MAX_FRAME).contains(&n) && n % 4 == 0))
    }

    /// True for a no-operation, which fills the space between functions.
    pub(crate) fn is_padding(&self, at: usize) -> bool {
        self.insn(at).is_some_and(|(i, _)| matches!(i, Insn::Sys(SysInsn::Nop { .. })))
    }

    /// True if the bytes at `at` read as code up to a return or jump. Data seldom passes.
    pub(crate) fn reads_as_code(&self, at: usize) -> bool {
        let mut p = at;
        for _ in 0..TRIAL {
            let Some((insn, len)) = self.insn(p) else { return false };
            if matches!(flow(&insn), Flow::Jump(_) | Flow::JumpReg | Flow::Return) {
                return match flow(&insn) {
                    Flow::Jump(t) => self.inside(t).is_some(),
                    _ => true,
                };
            }
            p += len;
        }
        false
    }
}

/// The bytes an instruction takes from the stack pointer.
fn frame(insn: &Insn) -> Option<i32> {
    match insn {
        Insn::Alu(AluInsn::Rri { op: AluImmOp::Addi, rd, ra, imm, .. })
            if rd.index() == STACK && ra.index() == STACK =>
        {
            Some(-imm)
        }
        Insn::Alu(AluInsn::Ri { op: AluRiOp::Addi, rd, imm, .. }) if rd.index() == STACK => Some(-imm),
        _ => None,
    }
}

/// How `insn` passes control on.
pub(crate) fn flow(insn: &Insn) -> Flow {
    match insn {
        Insn::Branch(BranchInsn::Jump { link: true, target, .. }) => Flow::Call(*target),
        Insn::Branch(BranchInsn::Jump { target, .. }) => Flow::Jump(*target),
        Insn::Branch(BranchInsn::JumpReg { link: true, .. }) => Flow::CallReg,
        Insn::Branch(BranchInsn::JumpReg { ra, .. }) if ra.index() == LINK => Flow::Return,
        Insn::Branch(BranchInsn::JumpReg { .. }) => Flow::JumpReg,
        Insn::Branch(
            BranchInsn::Flag { target, .. } | BranchInsn::CondRr { target, .. } | BranchInsn::CondRi { target, .. },
        ) => Flow::Branch(*target),
        Insn::Ext(e) => e
            .operands()
            .iter()
            .find_map(|o| if let Operand::Target(t) = o { Some(Flow::Branch(*t)) } else { None })
            .unwrap_or(Flow::Next),
        Insn::Sys(SysInsn::Op(SysOp::Rfe)) => Flow::Return,
        _ => Flow::Next,
    }
}
