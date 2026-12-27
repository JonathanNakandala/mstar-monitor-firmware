//! The per-instruction rules: allowed list, interrupt registers, special registers, writes.

use crate::decl::Plan;
use crate::input::{Input, field, numbers};
use crate::report::Report;
use crate::step::Store;
use crate::value::{State, Val};
use emu_aeon_decode::{Insn, Operand, SprInsn, reg_use};
use serde_json::Value;

/// The list of state interrupts do not save.
pub(crate) struct Irq {
    gprs: Vec<u32>,
    sprs: Vec<u32>,
    mnemonics: Vec<String>,
    /// Special registers whose use by patch code the project has reviewed. A patch's own `[lint]` cannot add to these.
    reviewed_read: Vec<u32>,
    reviewed_write: Vec<u32>,
}

impl Irq {
    /// Reads the file. Unless its status is `established`, the rule is reported as not checked; what it already lists
    /// still fails.
    pub(crate) fn new(input: &Input, report: &mut Report) -> Self {
        let v = &input.irq;
        if field(v, "status").as_str() != Some("established") {
            let why = field(v, "why").as_str().unwrap_or("no interrupt register list was given");
            report.unchecked("irq-registers", format!("the list is not yet established: {why}"));
        }
        let names = field(v, "unsaved_mnemonic_prefixes").as_array();
        Self {
            gprs: numbers(field(v, "unsaved_gprs")),
            sprs: numbers(field(v, "unsaved_sprs")),
            mnemonics: names
                .map(|a| a.iter().filter_map(Value::as_str).map(str::to_owned).collect())
                .unwrap_or_default(),
            reviewed_read: numbers(field(v, "reviewed_spr_read")),
            reviewed_write: numbers(field(v, "reviewed_spr_write")),
        }
    }
}

/// Checks one reached instruction before it is applied.
pub(crate) fn instruction(input: &Input, plan: &Plan, irq: &Irq, s: &State, pc: u32, insn: &Insn, r: &mut Report) {
    let name = insn.mnemonic();
    if !input.allowed.contains(&(name.clone(), insn.len())) {
        r.fail("allowed", format!("{pc:#x}: {name} is not on the allowed list"));
    }
    // Vector registers, accumulators and queues are seen in the operands, whatever the instruction is called.
    let state = insn.operands().iter().any(|o| matches!(o, Operand::Vreg(_) | Operand::Tag(..)));
    if state || irq.mnemonics.iter().any(|p| name.starts_with(p.as_str())) {
        r.fail("irq-registers", format!("{pc:#x}: {name} uses state that interrupts do not save"));
    }
    let used = reg_use(insn);
    for reg in used.reads.iter().chain(&used.writes) {
        if irq.gprs.contains(&u32::from(*reg)) {
            r.fail("irq-registers", format!("{pc:#x}: {name} uses r{reg}, which interrupts do not save"));
        }
    }
    let Insn::Spr(spr) = insn else { return };
    let (number, write) = match spr {
        SprInsn::Mfspr { ra, spr, .. } => (s.get(ra.index()).add(i32::from(spr.0)), false),
        SprInsn::Mtspr { ra, spr, .. } => (s.get(ra.index()).add(i32::from(spr.0)), true),
        SprInsn::Mfspr1 { spr, .. } => (Val::Const(u32::from(spr.0)), false),
        SprInsn::Mtspr1 { spr, .. } => (Val::Const(u32::from(spr.0)), true),
    };
    let Val::Const(n) = number else {
        let what = format!("{pc:#x}: {name} of a special register whose number is not known");
        r.fail("irq-registers", what.clone());
        r.fail("spr", what);
        return;
    };
    let (list, reviewed, what) = if write {
        (&plan.spr_write, &irq.reviewed_write, "write")
    } else {
        (&plan.spr_read, &irq.reviewed_read, "read")
    };
    if irq.sprs.contains(&n) {
        r.fail("irq-registers", format!("{pc:#x}: {name} uses special register {n:#x}, which interrupts do not save"));
    } else if !reviewed.contains(&n) {
        r.fail("irq-registers", format!("{pc:#x}: {what} of special register {n:#x} has not been reviewed"));
    }
    if !list.contains(&n) {
        r.fail("spr", format!("{pc:#x}: {what} of special register {n:#x} is not declared"));
    }
}

/// Checks a store. `sp` is the current stack pointer offset.
pub(crate) fn store(plan: &Plan, pc: u32, sp: i32, st: Store, code: &dyn Fn(u32, u32) -> bool, r: &mut Report) {
    let allowed = |a: u32, len: u32| {
        let end = a.saturating_add(len);
        (a >= plan.own.0 && end <= plan.own.1) || plan.writes.iter().any(|&(lo, hi)| a >= lo && end <= hi)
    };
    if let Val::Const(a) | Val::Near(a) = st.at
        && let Some(why) = crate::ram::forbidden(plan, a, st.len)
    {
        r.fail("writes", format!("{pc:#x}: write to {a:#x}, {why}"));
    }
    match st.at {
        Val::Const(a) if !allowed(a, st.len) => {
            r.fail(
                "writes",
                format!("{pc:#x}: write of {} bytes to {a:#x}, outside the module and not declared", st.len),
            );
        }
        Val::Const(a) if code(a, st.len) => {
            r.fail("writes", format!("{pc:#x}: write into the module's own code at {a:#x}"));
        }
        Val::Near(a) if !allowed(a, 1) => {
            r.fail("writes", format!("{pc:#x}: indexed write from {a:#x}, outside the module and not declared"));
        }
        Val::Sp(k) if k < sp => r.fail("stack", format!("{pc:#x}: write {} bytes below the stack pointer", sp - k)),
        Val::Unknown | Val::Entry(_) => {
            r.note(format!("{pc:#x}: store through a pointer the bytes do not determine"));
        }
        _ => {}
    }
}
