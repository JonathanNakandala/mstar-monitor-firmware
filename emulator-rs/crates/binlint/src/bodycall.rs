//! `lint.body_call`: the one call through a register that a loader module may make. The menu manager calls the code it
//! loaded from a flash copy. That code is not part of the module file, so no rule here can follow it; the declaration
//! names the call, the address the code was loaded at, and who checks that code instead (the tools that write a copy
//! take only code the slot lint passed). The call is accepted only where the bytes agree with the declaration: it is
//! the only such call, it is where the declaration says, and its target is the declared address plus an offset. It is
//! listed in the report as accepted, never passed in silence. Anything else fails.

use crate::callguard::Guard;
use crate::decl::Plan;
use crate::input::{Input, Target, field, number};
use crate::value::Val;
use crate::walk::Walker;

/// The declaration.
#[derive(Clone, Debug)]
pub(crate) struct BodyCall {
    /// Address of the call instruction.
    at: u32,
    /// Where the called code was loaded; the call goes there plus the entry offset of its header.
    body: u32,
    why: String,
}

/// Reads `lint.body_call = {at, body, why}`.
pub(crate) fn declare(input: &Input, plan: &mut Plan) -> Result<(), String> {
    let d = field(field(&input.desc, "lint"), "body_call");
    if d.is_null() {
        return Ok(());
    }
    let get = |k: &str| number(field(d, k)).ok_or_else(|| format!("`lint.body_call` without `{k}`"));
    let (at, body) = (get("at")?, get("body")?);
    let why = field(d, "why").as_str().map(str::trim).filter(|w| !w.is_empty());
    let why = why.ok_or("`lint.body_call` without `why`: say who checks the called code")?.to_owned();
    if !matches!(input.target, Target::Module(_)) {
        return Err("`lint.body_call` is for a loader module only".into());
    }
    if plan.indirect {
        return Err("`lint.body_call` and `lint.indirect` cannot both be declared".into());
    }
    // The module must have put the code there itself.
    if !plan.writes.iter().any(|w| w.0 == body) {
        return Err(format!("`lint.body_call`: no declared write range starts at {body:#x}, where the body would be"));
    }
    plan.body_call = Some(BodyCall { at, body, why });
    Ok(())
}

impl Walker<'_> {
    /// A call at `pc` through a register that holds `held`, which is not a constant.
    pub(crate) fn unknown_call(&mut self, pc: u32, held: Val) {
        if let Some(d) = &self.plan.body_call {
            if d.at == pc && held == Val::Near(d.body) {
                self.body_call_seen = true;
                let (body, why) = (d.body, &d.why);
                self.report.accept(format!("{pc:#x}: declared call of the body at {body:#x} plus an offset ({why})"));
                self.report.note(format!("{pc:#x}: the stack figure leaves out the body this declared call runs"));
            } else {
                let (at, body) = (d.at, d.body);
                self.report.fail(
                    "branches",
                    format!(
                        "{pc:#x}: call through a register which holds {held:?}; `lint.body_call` allows one, at \
                         {at:#x}, to {body:#x} plus an offset"
                    ),
                );
            }
        } else if self.plan.indirect {
            Guard::unknown_call(self.plan, pc, &mut self.report);
            self.report.note(format!("{pc:#x}: indirect call, target unknown"));
            // A patch has no other bound for it; a loader module runs a body that is not part of the file.
            if self.plan.module.is_none() {
                self.report.fail("stack", format!("{pc:#x}: indirect call, its stack use cannot be bounded"));
            } else {
                self.report.note(format!("{pc:#x}: the stack figure leaves out the target of the indirect call"));
            }
        } else {
            self.report.fail("branches", format!("{pc:#x}: call through a register the bytes do not determine"));
        }
    }
}

/// A declaration that no call answers to is wrong: the code moved, or the call is gone.
pub(crate) fn finish(w: &mut Walker<'_>) {
    if let Some(d) = &w.plan.body_call
        && !w.body_call_seen
    {
        let (at, body) = (d.at, d.body);
        w.report.fail("declared", format!("`lint.body_call`: no call at {at:#x} to {body:#x} plus an offset"));
    }
}
