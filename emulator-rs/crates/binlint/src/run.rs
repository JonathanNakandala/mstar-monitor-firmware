//! Starts the walk at every entry and applies the rules that need all of it.

use crate::decl::{Kind, Plan, function_of};
use crate::flow::Irq;
use crate::input::{Input, Target, field, number};
use crate::report::Report;
use crate::stock;
use crate::value::Val;
use crate::walk::{Summary, Unit, Walker};
use std::collections::{BTreeMap, BTreeSet};

/// Walks all our code and reports into `report`.
pub(crate) fn run(input: &Input, plan: &Plan, report: &mut Report) {
    let irq = Irq::new(input, report);
    let mut w = Walker::new(input, plan, irq, std::mem::take(report));
    let mut bounds = Vec::new();
    let unknown = [Val::Unknown; 6];
    for (i, r) in plan.ranges.iter().enumerate() {
        let unit = match r.kind {
            Kind::Function => Unit::Function,
            Kind::Site => Unit::Site(i),
            Kind::Data => continue,
        };
        bounds.push((r.start, w.unit(r.start, unit, unknown)));
    }
    if let Some(entry) = plan.entry {
        bounds.push((entry, w.unit(entry, Unit::Function, unknown)));
    }
    for h in &plan.slot {
        if w.ours(h.target) {
            let unit = h.site.map_or(Unit::Function, Unit::Site);
            bounds.push((h.target, w.unit(h.target, unit, unknown)));
        }
    }
    for &root in &input.roots {
        if w.ours(root) && !w.reached.contains_key(&root) {
            bounds.push((root, w.unit(root, Unit::Function, unknown)));
        }
    }
    crate::bodycall::finish(&mut w);
    intent(&mut w);
    crate::ram::declared_writes(plan, &mut w.report);
    coverage(&mut w);
    stack(&mut w, &bounds);
    crate::drive::calls(input, &w.stock_calls, &mut w.report);
    *report = w.report;
}

/// What the author wrote as a number or a stock name must be where the built code goes.
fn intent(w: &mut Walker<'_>) {
    for (i, r) in w.plan.ranges.iter().enumerate() {
        for (want, text) in &r.intended {
            let got = w.targets.get(&i);
            if !got.is_some_and(|t| t.contains(want)) {
                let got: Vec<String> = got.into_iter().flatten().map(|t| format!("{t:#x}")).collect();
                let got = got.join(", ");
                w.report
                    .fail("intent", format!("site {:#x}: `{text}` means {want:#x}; the bytes go to [{got}]", r.start));
            }
        }
    }
}

/// Instructions do not overlap, none lies in unused space, and what was never reached is counted.
fn coverage(w: &mut Walker<'_>) {
    let mut end = 0u32;
    for (&at, &len) in &w.reached {
        if at < end {
            w.report.fail("decode", format!("{at:#x}: two paths decode overlapping instructions"));
        }
        end = at + len as u32;
    }
    let (lo, hi) = w.plan.own;
    let Target::Patched(new) = &w.input.target else { return };
    let at = |a: u32| new.get(a.wrapping_sub(w.input.base) as usize).copied().unwrap_or(0);
    let used = (lo..hi).rev().find(|&a| at(a) != 0).map_or(lo, |a| a + 1);
    if let Some((&a, _)) = w.reached.range(used..hi).next() {
        w.report.fail("decode", format!("{a:#x}: execution runs into unused space"));
    }
    let mut covered = vec![false; (hi - lo) as usize];
    for (&a, &len) in w.reached.range(lo..hi) {
        for b in a..(a + len as u32).min(hi) {
            if let Some(seen) = covered.get_mut((b - lo) as usize) {
                *seen = true;
            }
        }
    }
    let left = (lo..used).filter(|&a| covered.get((a - lo) as usize) != Some(&true) && at(a) != 0).count();
    w.report.note(format!(
        "{} bytes of the module's space are used, {left} non-zero bytes are never reached (data or dead code)",
        used - lo
    ));
}

/// Our code by the stock function it sits in. Sites in one function run one after another; a hooked entry nests them.
fn patched(w: &Walker<'_>, bounds: &[(u32, Summary)]) -> BTreeMap<u32, stock::Patched> {
    let mut out: BTreeMap<u32, (stock::Patched, u32, u32)> = BTreeMap::new();
    for (at, unit) in bounds {
        if w.range_at(*at).is_none() {
            continue;
        }
        let entry = function_of(w.input, *at).map_or(*at, |f| f.0);
        let (p, hook, site) = out.entry(entry).or_default();
        if w.hooked(*at) {
            p.replaced = true;
            *hook = unit.depth;
        } else {
            *site = (*site).max(unit.depth);
        }
        p.runs.extend(&unit.runs);
    }
    let sum = |(mut p, hook, site): (stock::Patched, u32, u32)| {
        p.frames = hook.saturating_add(site);
        p
    };
    out.into_iter().map(|(at, v)| (at, sum(v))).collect()
}

/// The stack the patch adds: its own frames, those it can have under the stock code it runs, and the interrupt share.
fn stack(w: &mut Walker<'_>, bounds: &[(u32, Summary)]) {
    let worst = bounds.iter().map(|b| b.1.depth).max().unwrap_or(0);
    let runs: BTreeSet<u32> = bounds.iter().flat_map(|b| b.1.runs.iter().copied()).collect();
    let mut ours = patched(w, bounds);
    crate::slot::patched(w.input, w.plan, bounds, &mut ours);
    let through = stock::bound(w.input, &runs, &ours);
    let limit = number(field(&w.input.policy, "max_stack")).unwrap_or(0);
    // An interrupt runs on the interrupted stack, so its share comes on top of our deepest frames.
    let share = number(field(&w.input.irq, "stack_bytes"));
    if share.is_none() {
        w.report.unchecked("stack", "the interrupt list gives no `stack_bytes`".to_owned());
    }
    let share = share.unwrap_or(0);
    let total = worst.saturating_add(through.bytes).saturating_add(share);
    let under = through.bytes;
    let sum = format!(
        "{worst} bytes of the module's frames + {under} of them under stock + {share} for an interrupt = {total}"
    );
    if total > limit {
        w.report.fail("stack", format!("{sum}, the policy allows {limit}"));
    }
    w.report.note(format!("stack bound: {sum} of {limit} allowed (stock frames not counted)"));
    let hex = |v: &[u32]| v.iter().map(|a| format!("{a:#x}")).collect::<Vec<_>>().join(" ");
    if through.bytes > 0 {
        w.report.note(format!("the module's frames under stock, deepest chain: {}", hex(&through.chain)));
    }
    w.report.note(format!(
        "stock stack not followed: of {} functions {} call through a register, so patch code reached only that way is \
         not seen",
        through.functions, through.indirect
    ));
    for at in through.reentered {
        let declared = if w.plan.reentry.contains(&at) { "declared in `lint.reentry`" } else { "not declared" };
        w.report.note(format!(
            "re-entry through stock ({declared}): what the module's code in {at:#x} runs can reach {at:#x} again; its frame is \
             counted for one extra level, deeper recursion is not bounded"
        ));
    }
    for (at, unit) in bounds {
        w.report.note(format!("stack from {at:#x}: {} bytes", unit.depth));
    }
    let calls: Vec<String> = w.stock_calls.iter().map(|a| format!("{a:#x}")).collect();
    w.report.note(format!("stock functions called or jumped to: {}", calls.join(" ")));
}
