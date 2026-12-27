//! Rules that compare the two images: every changed byte is declared, and nothing in stock jumps or points into the
//! middle of a replaced range or into the space our code takes.

use crate::decl::{Kind, Plan};
use crate::input::{Input, Target};
use crate::report::Report;
use crate::step::{Code, decode_at, target};
use emu_aeon_decode::{AluImmOp, AluInsn, AluRiOp, BranchInsn, Insn};
use std::collections::BTreeSet;

/// Every byte that differs lies in a declared range or in the free space, which stock left zero.
pub(crate) fn declared(input: &Input, plan: &Plan, report: &mut Report) {
    let Target::Patched(new) = &input.target else { return };
    let (lo, hi) = plan.own;
    let cave = (lo.wrapping_sub(input.base) as usize)..(hi.wrapping_sub(input.base) as usize);
    match input.stock.get(cave) {
        Some(c) if c.iter().all(|b| *b == 0) => {}
        _ => report.fail("declared", format!("the free space {lo:#x}..{hi:#x} is not all zero in stock")),
    }
    let mut run: Option<(u32, u32)> = None;
    let mut runs = Vec::new();
    for (i, (a, b)) in input.stock.iter().zip(new).enumerate() {
        let at = input.base + i as u32;
        let ours = (lo..hi).contains(&at) || plan.ranges.iter().any(|r| (r.start..r.end).contains(&at));
        if a != b && !ours {
            run = match run {
                Some((s, e)) if e == at => Some((s, at + 1)),
                other => {
                    runs.extend(other);
                    Some((at, at + 1))
                }
            };
        }
    }
    runs.extend(run);
    for (s, e) in runs.iter().take(20) {
        report.fail("declared", format!("undeclared change at {s:#x}..{e:#x}"));
    }
}

/// Instructions of every listed stock function decoded in order, and every aligned word: none may lead inside a
/// replaced range (its first byte excepted) or into the free space.
pub(crate) fn inbound(input: &Input, plan: &Plan, report: &mut Report) {
    if plan.module.is_some() {
        return;
    }
    let code = Code { base: input.base, bytes: &input.stock };
    let (lo, hi) = plan.own;
    let inside = |t: u32| plan.ranges.iter().find(|r| r.kind != Kind::Data && t > r.start && t < r.end);
    for &entry in input.bounds.keys() {
        let size = crate::decl::extent(input, entry);
        let mut pc = entry;
        let mut high = [None::<u32>; 32];
        while pc < entry.saturating_add(size) {
            let Some((insn, n)) = decode_at(&code, pc) else { break };
            if let Some(t) = target(&insn) {
                if let Some(r) = inside(t)
                    && !(r.start..r.end).contains(&pc)
                {
                    report
                        .fail("inbound", format!("the stock branch at {pc:#x} goes to {t:#x}, inside {:#x}", r.start));
                }
                if (lo..hi).contains(&t) {
                    report.fail("inbound", format!("the stock branch at {pc:#x} goes into the free space ({t:#x})"));
                }
            }
            if let Some(v) = constant(&insn, &mut high)
                && let Some(r) = inside(v).filter(|r| r.inner.contains(&v))
            {
                report.fail("inbound", format!("stock builds the address {v:#x} at {pc:#x}, inside {:#x}", r.start));
            }
            pc += n as u32;
        }
    }
    for r in plan.ranges.iter().filter(|r| r.kind == Kind::Function) {
        if let Some(pc) = loops_back(&code, r.start)
            && !(r.start..r.end).contains(&pc)
        {
            report.fail("inbound", format!("the branch at {pc:#x} loops to the hooked entry {:#x}", r.start));
        }
    }
    for (i, w) in input.stock.as_chunks::<4>().0.iter().enumerate() {
        let v = u32::from_be_bytes(*w);
        if let Some(r) = inside(v).filter(|r| r.inner.contains(&v)) {
            let at = input.base + 4 * i as u32;
            report.fail("inbound", format!("the word at {at:#x} is {v:#x}, inside {:#x} (jump table?)", r.start));
        }
    }
}

/// A jump other than a call, in the code reachable from `entry` without leaving by a call or a register, that goes back
/// to `entry`: with a hook there, a loop would run it again.
fn loops_back(code: &Code<'_>, entry: u32) -> Option<u32> {
    let mut work = vec![entry];
    let mut seen = BTreeSet::new();
    while let Some(pc) = work.pop() {
        if seen.len() > 0x4000 || !seen.insert(pc) {
            continue;
        }
        let Some((insn, n)) = decode_at(code, pc) else { continue };
        let next = pc + n as u32;
        match &insn {
            Insn::Branch(BranchInsn::JumpReg { link: false, .. }) => {}
            Insn::Branch(BranchInsn::Jump { link: false, target, .. }) => work.push(*target),
            Insn::Branch(
                BranchInsn::Flag { target, .. } | BranchInsn::CondRr { target, .. } | BranchInsn::CondRi { target, .. },
            ) => {
                work.extend([*target, next]);
            }
            Insn::Unknown { .. } => continue,
            _ => work.push(next),
        }
        if !crate::step::is_call(&insn) && target(&insn) == Some(entry) {
            return Some(pc);
        }
    }
    None
}

/// The value of an `ori`/`addi` that completes a `movhi` seen earlier in the same function.
fn constant(insn: &Insn, high: &mut [Option<u32>; 32]) -> Option<u32> {
    let writes = emu_aeon_decode::reg_use(insn).writes;
    let out = match insn {
        Insn::Alu(AluInsn::Rri { op, ra, imm, .. }) => high.get(ra.index()).copied().flatten().and_then(|h| match op {
            AluImmOp::Ori => Some(h | imm.cast_unsigned()),
            AluImmOp::Addi => Some(h.wrapping_add_signed(*imm)),
            _ => None,
        }),
        _ => None,
    };
    for w in writes {
        if let Some(slot) = high.get_mut(usize::from(w)) {
            *slot = None;
        }
    }
    if let Insn::Alu(AluInsn::Ri { op: AluRiOp::Movhi, rd, imm, .. }) = insn
        && let Some(slot) = high.get_mut(rd.index())
    {
        *slot = Some(imm.cast_unsigned() << 16);
    }
    out
}
