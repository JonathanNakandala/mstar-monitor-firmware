//! The shadow stack of calls: frames opened by `jal` and `jalr`, closed at the return address or when r1 rises above them,
//! and the use of each function of a tested range.

use super::monitor::Monitor;
use super::report::FunctionUse;
use emu_aeon_decode::{BranchInsn, Insn, SysInsn};

/// Frames kept at most (jumps that link and never return would grow the list).
const MAX_FRAMES: usize = 4096;

/// One call on the shadow stack.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Frame {
    /// First instruction of the callee (0 until it runs).
    pub(crate) target: u32,
    /// Return address.
    pub(crate) ret: u32,
    /// r1 at the call.
    pub(crate) sp: u32,
    /// Lowest r1 while this frame or a callee ran.
    pub(crate) low: u32,
    /// Lowest r1 while this frame's own instructions in a tested range ran.
    pub(crate) own_low: u32,
    /// Registers this frame has changed (bit n for rn): a store of an unchanged one saves the caller's value.
    pub(crate) written: u32,
    /// Its first instruction inside a tested range.
    pub(crate) ranged: Option<u32>,
}

impl Frame {
    pub(crate) fn new(ret: u32, sp: u32) -> Self {
        Self { target: 0, ret, sp, low: sp, own_low: sp, written: 0, ranged: None }
    }
}

/// The main line, or one interrupt on top of it.
pub(crate) struct Context {
    pub(crate) frames: Vec<Frame>,
    /// Registers to take up again when the interrupt is over.
    pub(crate) resume: [u32; 32],
}

impl Monitor {
    pub(crate) fn top(&mut self) -> Option<&mut Frame> {
        self.contexts.last_mut().and_then(|c| c.frames.last_mut())
    }

    pub(crate) fn note_function(&mut self, f: Frame) {
        let Some(entry) = f.ranged else { return };
        let e = self.functions.entry(entry).or_insert(FunctionUse { entry, ..FunctionUse::default() });
        e.calls += 1;
        e.frame = e.frame.max(f.sp.saturating_sub(f.own_low));
        e.with_callees = e.with_callees.max(f.sp.saturating_sub(f.low));
    }

    /// Takes the top call off; false if only the root frame is left.
    pub(crate) fn pop(&mut self) -> bool {
        let Some(c) = self.contexts.last_mut() else { return false };
        if c.frames.len() < 2 {
            return false;
        }
        let Some(f) = c.frames.pop() else { return false };
        if let Some(parent) = c.frames.last_mut() {
            parent.low = parent.low.min(f.low);
        }
        self.note_function(f);
        true
    }

    /// Frames still open, for the report.
    pub(crate) fn live_frames(&self) -> impl Iterator<Item = &Frame> {
        self.contexts.iter().flat_map(|c| c.frames.iter())
    }

    /// Pops the frames that are over when `pc` runs with r1 = `sp`.
    pub(crate) fn returns(&mut self, pc: u32, sp: u32) {
        while let Some(&mut f) = self.top() {
            if !(sp > f.sp || (pc == f.ret && sp >= f.sp)) || !self.pop() {
                break;
            }
        }
    }

    /// Calls push a frame; `rfe` ends an interrupt taken through a vector.
    pub(crate) fn control(&mut self, insn: &Insn, r: &[u32; 32]) {
        match insn {
            Insn::Branch(BranchInsn::Jump { link: true, .. } | BranchInsn::JumpReg { link: true, .. }) => {
                if let Some(c) = self.contexts.last_mut() {
                    if c.frames.len() >= MAX_FRAMES {
                        c.frames.remove(1);
                    }
                    c.frames.push(Frame::new(r[9], r[1]));
                }
            }
            Insn::Sys(SysInsn::Op(op)) if op.name() == "rfe" => {
                let now = self.r;
                self.leave();
                self.r = now;
            }
            _ => {}
        }
    }
}
