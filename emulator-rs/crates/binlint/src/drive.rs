//! The `drive` rule: a patch may not change what drives the backlight or the panel. The policy lists stock bytes
//! (tables, variables, code) that must stay as they are, single bytes that may only take a tested range of values,
//! and stock functions that our code may not call. No patch description can lift it; only the policy file can.
//!
//! It sees changed bytes, declared fixed writes and direct or constant calls. It does not see stores through
//! pointers, register writes made through a general stock writer, or what a module changes while it runs.

use crate::decl::Plan;
use crate::input::{Input, Target, field, number};
use crate::report::Report;
use serde_json::Value;
use std::collections::BTreeSet;

const RULE: &str = "drive";

/// `(start, end, what)` of each entry of the policy list `key`; a missing length is one byte.
fn entries<'a>(input: &'a Input, key: &str, report: &mut Report) -> Vec<(u32, u32, &'a Value)> {
    let mut out = Vec::new();
    for e in field(field(&input.policy, "drive"), key).as_array().into_iter().flatten() {
        let len = field(e, "len");
        let len = if len.is_null() { Some(1) } else { number(len) };
        match (number(field(e, "addr")), len) {
            (Some(at), Some(len)) if len > 0 => out.push((at, at.saturating_add(len), e)),
            _ => report.unchecked(RULE, format!("bad entry in `drive.{key}`: {e}")),
        }
    }
    out
}

fn what(e: &Value) -> &str {
    field(e, "what").as_str().unwrap_or("")
}

/// Changed bytes and declared writes.
pub(crate) fn data(input: &Input, plan: &Plan, report: &mut Report) {
    if !field(&input.policy, "drive").is_object() {
        report.unchecked(RULE, "the policy has no `drive` list".to_owned());
        return;
    }
    let ranges = entries(input, "ranges", report);
    let bounds = entries(input, "bounds", report);
    for &(start, end, e) in &ranges {
        for &(lo, hi) in &plan.writes {
            if lo < end && start < hi {
                report.fail(RULE, format!("declared write {lo:#x}..{hi:#x} touches {}", what(e)));
            }
        }
        let Target::Patched(new) = &input.target else { continue };
        for at in start..end {
            let i = at.wrapping_sub(input.base) as usize;
            let (Some(&old), Some(&now)) = (input.stock.get(i), new.get(i)) else { continue };
            let allowed = bounds.iter().any(|&(b, _, l)| {
                let range = number(field(l, "min")).zip(number(field(l, "max")));
                b == at && range.is_some_and(|(min, max)| (min..=max).contains(&u32::from(now)))
            });
            if old != now && !allowed {
                report.fail(RULE, format!("{at:#x}: {old} becomes {now} in {}", what(e)));
                break;
            }
        }
    }
}

/// Stock functions our code calls or jumps to.
pub(crate) fn calls(input: &Input, called: &BTreeSet<u32>, report: &mut Report) {
    for (at, _, e) in entries(input, "calls", report) {
        if called.contains(&at) {
            report.fail(RULE, format!("the module's code calls {at:#x}, {}", what(e)));
        }
    }
}

/// The stock bytes slot code overwrites at run time must not be on the list either.
pub(crate) fn hooks(input: &Input, plan: &Plan, report: &mut Report) {
    for (lo, hi, e) in entries(input, "ranges", report) {
        for r in plan.ranges.iter().filter(|r| r.start < hi && lo < r.end) {
            report.fail(RULE, format!("hook {:#x} changes {}", r.start, what(e)));
        }
    }
}
