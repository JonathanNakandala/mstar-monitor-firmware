//! RAM a patch may not store to: what stock write-protects at boot, and heap that nothing reserved for us. The stock
//! allocator hands out everything from the break word upwards (the main stack first), so RAM there is ours only when
//! the image raises that word (`reserve_heap` in a description) or, for a module, the loader has raised it.
//!
//! Only fixed and fixed-plus-index stores are seen. No patch description can lift a range; only the policy file can.

use crate::decl::{Kind, Plan, Range};
use crate::input::{Input, Target, field, number};
use crate::report::Report;
use std::collections::BTreeSet;

fn value(v: &serde_json::Value, what: &str) -> Result<u32, String> {
    number(v).ok_or_else(|| format!("policy: `{what}` is not a number"))
}

/// The word of the patched image at `at`, little-endian as the application reads it.
fn word(input: &Input, image: &[u8], at: u32) -> Option<u32> {
    let i = at.checked_sub(input.base)? as usize;
    image.get(i..i + 4).and_then(|b| b.try_into().ok()).map(u32::from_le_bytes)
}

/// Fills `plan.forbidden` from the policy's `ram`, and declares the break word when the description reserves heap.
pub(crate) fn plan(input: &Input, plan: &mut Plan) -> Result<(), String> {
    let ram = field(&input.policy, "ram");
    for e in field(ram, "no_write").as_array().into_iter().flatten() {
        let at = value(field(e, "addr"), "ram.no_write.addr")?;
        let len = value(field(e, "len"), "ram.no_write.len")?;
        let why = field(e, "what").as_str().unwrap_or("protected").to_owned();
        plan.forbidden.push((at, at.saturating_add(len), why));
    }
    let reserve = field(&input.desc, "reserve_heap");
    let heap = field(ram, "heap");
    if heap.is_null() {
        return if reserve.is_null() { Ok(()) } else { Err("`reserve_heap` needs `ram.heap` in the policy".into()) };
    }
    let at = value(field(heap, "word"), "ram.heap.word")?;
    let base = value(field(heap, "base"), "ram.heap.base")?;
    let end = value(field(heap, "end"), "ram.heap.end")?;
    let free_from = match &input.target {
        Target::Module(_) | Target::Slot(_) => value(field(heap, "module_reserve"), "ram.heap.module_reserve")?,
        Target::Patched(_) if reserve.is_null() => base,
        Target::Patched(new) => {
            let top = number(reserve).ok_or("`reserve_heap` is not an address")?;
            if !(base..end).contains(&top) {
                return Err(format!("`reserve_heap` {top:#x} is outside the heap {base:#x}..{end:#x}"));
            }
            if word(input, &input.stock, at) != Some(base) || word(input, new, at) != Some(top) {
                return Err(format!("`reserve_heap`: the word at {at:#x} does not go from {base:#x} to {top:#x}"));
            }
            plan.ranges.push(Range {
                start: at,
                end: at + 4,
                kind: Kind::Data,
                old_targets: BTreeSet::new(),
                may_write: BTreeSet::new(),
                inner: BTreeSet::new(),
                returns: false,
                intended: Vec::new(),
            });
            top
        }
    };
    plan.forbidden.push((free_from, end, "heap that is not reserved (stock hands it out)".to_owned()));
    Ok(())
}

/// Why a store of `len` bytes at `at` is refused.
pub(crate) fn forbidden(plan: &Plan, at: u32, len: u32) -> Option<&str> {
    let end = at.saturating_add(len);
    plan.forbidden.iter().find(|&&(lo, hi, _)| at < hi && lo < end).map(|(_, _, why)| why.as_str())
}

/// A declaration does not make a forbidden range writable.
pub(crate) fn declared_writes(plan: &Plan, report: &mut Report) {
    for &(lo, hi) in &plan.writes {
        if let Some(why) = forbidden(plan, lo, hi.saturating_sub(lo)) {
            report.fail("writes", format!("declared write {lo:#x}..{hi:#x}: {why}"));
        }
    }
}
