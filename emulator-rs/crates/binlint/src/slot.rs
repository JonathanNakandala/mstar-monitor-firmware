//! Slot code (`AESL`, loaded above 8 MiB by the manager) writes its hooks into stock code at run time. The description
//! lists them (`hooks`, as the block's build writes `menu.json`); here the list is held against the block's own table
//! and against stock, and every target becomes an entry of our code.

use crate::decl::{Kind, Plan, function_of, range};
use crate::input::{Input, Target, field, number};
use crate::report::Report;
use crate::step::{Code, decode_at, is_call, target};
use crate::stock::Patched;
use crate::walk::Summary;
use std::collections::BTreeMap;

const HEADER: usize = 32;
/// The layouts of one entry of the block's table: address, group, length, 7 old, 7 new, padding. The group is one byte
/// (20-byte entries), two or four (24-byte entries); given as its width and the entry size.
const LAYOUTS: [(usize, usize); 3] = [(1, 20), (2, 24), (4, 24)];

/// One hook the block writes.
#[derive(Clone, Debug)]
pub(crate) struct Hook {
    pub(crate) at: u32,
    pub(crate) len: u32,
    pub(crate) target: u32,
    group: u32,
    old: Vec<u8>,
    new: Vec<u8>,
    /// A jump at a function entry; otherwise a `bg.jal` whose target changes, or a declared site.
    pub(crate) function: bool,
    /// For a jump inside a function that `lint.sites` declares: the index of its range in the plan.
    pub(crate) site: Option<usize>,
}

impl Plan {
    /// Where a call of the stock function at `at` goes when slot code has hooked its entry.
    pub(crate) fn redirect(&self, at: u32) -> Option<u32> {
        self.slot.iter().find(|h| h.function && h.at == at).map(|h| h.target)
    }
}

fn unhex(text: &str) -> Vec<u8> {
    let byte = |i: usize| text.get(i..i + 2).and_then(|b| u8::from_str_radix(b, 16).ok());
    (0..text.len() / 2).filter_map(|i| byte(2 * i)).collect()
}

/// The body of the slot file, as the plan of a module.
pub(crate) fn body(file: &[u8], plan: &mut Plan) -> Result<(), String> {
    let word = |at: usize| file.get(at..at + 4).and_then(|b| b.try_into().ok()).map(u32::from_le_bytes);
    let (Some(b"AESL"), Some(load), Some(len), Some(entry)) = (file.get(..4), word(12), word(16), word(20)) else {
        return Err("not a slot file (no AESL header)".into());
    };
    let body = file.get(HEADER..HEADER + len as usize).ok_or("slot body is shorter than its header says")?;
    if entry >= len {
        return Err("slot entry is outside its body".into());
    }
    plan.own = (load, load + len);
    plan.module = Some((load, body.to_vec()));
    plan.entry = Some(load + entry);
    Ok(())
}

fn declared(input: &Input) -> Result<Vec<Hook>, String> {
    let list = field(&input.desc, "hooks").as_array().ok_or("a slot needs `hooks` in the description")?;
    let one = |h: &serde_json::Value| {
        let get = |k: &str| number(field(h, k)).ok_or_else(|| format!("hook without `{k}`: {h}"));
        let bytes = |k: &str| unhex(field(h, k).as_str().unwrap_or(""));
        let (old, new) = (bytes("old"), bytes("new"));
        if !(4..=7).contains(&old.len()) || old.len() != new.len() {
            return Err(format!("hook with unusable bytes: {h}"));
        }
        let group = get("group")?;
        let len = old.len() as u32;
        Ok(Hook { at: get("address")?, len, target: get("target")?, group, old, new, function: false, site: None })
    };
    list.iter().map(one).collect()
}

/// An entry of the block's table that the installer would act on.
fn entry_of_stock(input: &Input, e: &[u8], width: usize) -> bool {
    let (Some(at), Some(&len)) = (e.get(..4).and_then(|b| b.try_into().ok()), e.get(4 + width)) else { return false };
    let at = u32::from_le_bytes(at).wrapping_sub(input.base) as usize;
    let old = e.get(5 + width..5 + width + usize::from(len));
    (4..=7).contains(&len) && old.is_some() && input.stock.get(at..at + usize::from(len)) == old
}

/// The bytes of the table that holds exactly `hooks`, if this layout can hold their groups.
fn bytes_of(hooks: &[Hook], (width, size): (usize, usize)) -> Option<Vec<u8>> {
    let mut want = Vec::new();
    for h in hooks {
        let start = want.len();
        want.extend(h.at.to_le_bytes());
        if h.group.to_le_bytes().get(width..)?.iter().any(|&b| b != 0) {
            return None;
        }
        want.extend(h.group.to_le_bytes().get(..width)?);
        want.push(h.len as u8);
        for bytes in [&h.old, &h.new] {
            want.extend(bytes);
            want.resize(want.len() + 7 - bytes.len(), 0);
        }
        want.resize(start + size, 0);
    }
    Some(want)
}

/// The declared list must be the block's table, all of it: what the block writes is then what was checked.
fn table(input: &Input, hooks: &[Hook], body: &[u8], report: &mut Report) {
    let mut found = Vec::new();
    for layout in LAYOUTS {
        let Some(want) = bytes_of(hooks, layout).filter(|w| !w.is_empty()) else { continue };
        let at = (0..body.len()).filter(|&i| body.get(i..i + want.len()) == Some(want.as_slice()));
        found.extend(at.map(|start| (start, want.len(), layout)));
    }
    let [(start, len, (width, size))] = found[..] else {
        let n = found.len();
        report.fail("declared", format!("the {} declared hooks are the block's table {n} times", hooks.len()));
        return;
    };
    for at in [start.checked_sub(size), Some(start + len)].into_iter().flatten() {
        if body.get(at..at + size).is_some_and(|e| entry_of_stock(input, e, width)) {
            report.fail("declared", format!("the block's table has a hook that is not declared (body +{at:#x})"));
        }
    }
}

/// `lint.sites`: the places inside stock functions that the block may replace by a jump into its body, each with the
/// registers its code leaves changed beyond those the replaced instructions write (`{at, clobbers}`).
fn sites(input: &Input) -> Result<BTreeMap<u32, Vec<u8>>, String> {
    let mut out = BTreeMap::new();
    for s in field(field(&input.desc, "lint"), "sites").as_array().into_iter().flatten() {
        let at = number(field(s, "at")).ok_or_else(|| format!("site without `at`: {s}"))?;
        let names = field(s, "clobbers").as_array().into_iter().flatten().filter_map(serde_json::Value::as_str);
        let regs = names.map(|c| c.trim_start_matches('r').parse().map_err(|_| format!("site {at:#x}: register {c}")));
        out.insert(at, regs.collect::<Result<_, _>>()?);
    }
    Ok(out)
}

/// Holds every hook against stock and fills `plan.slot`.
pub(crate) fn hooks(input: &Input, plan: &mut Plan, report: &mut Report) -> Result<(), String> {
    let Target::Slot(_) = &input.target else { return Ok(()) };
    let mut hooks = declared(input)?;
    if let Some((_, body)) = &plan.module {
        table(input, &hooks, body, report);
    }
    let stock = Code { base: input.base, bytes: &input.stock };
    let declared_sites = sites(input)?;
    let mut ranges = Vec::new();
    let mut end = 0;
    hooks.sort_by_key(|h| h.at);
    for h in &mut hooks {
        let at = h.at;
        let now = input.stock.get(at.wrapping_sub(input.base) as usize..).and_then(|s| s.get(..h.old.len()));
        if now != Some(h.old.as_slice()) {
            report.fail("declared", format!("hook {at:#x}: the old bytes are not stock's"));
        }
        if at < end {
            report.fail("declared", format!("hook {at:#x} overlaps the one before it"));
        }
        end = at + h.len;
        if !(plan.own.0..plan.own.1).contains(&h.target) {
            report.fail("branches", format!("hook {at:#x} goes to {:#x}, not in the block", h.target));
        }
        let mut r = range(input, at, h.len)?;
        h.function = r.kind == Kind::Function;
        let site = declared_sites.get(&at).filter(|_| r.kind == Kind::Site);
        let code = Code { base: at, bytes: &h.new };
        let jump = decode_at(&code, at);
        let goes = jump.as_ref().and_then(|(i, _)| target(i));
        let linked = jump.as_ref().is_some_and(|(i, _)| is_call(i));
        let jumps = h.function || site.is_some();
        if goes != Some(h.target) || linked == jumps {
            let what = if jumps { "a jump" } else { "a call" };
            report.fail("intent", format!("hook {at:#x}: the new bytes are not {what} to {:#x}", h.target));
        }
        if let Some(regs) = site {
            r.may_write.extend(regs);
            report.note(format!("hook {at:#x}: a declared site inside a function"));
            // In the plan the range is only what the walk of the target is held to: stock's bytes there are not ours.
            h.site = Some(plan.ranges.len());
            let mut held = r.clone();
            held.kind = Kind::Data;
            plan.ranges.push(held);
        } else if !h.function {
            let old = decode_at(&stock, at);
            let callee = old.as_ref().filter(|(i, n)| is_call(i) && *n == h.len as usize).and_then(|(i, _)| target(i));
            match callee {
                Some(c) if input.functions.contains_key(&c) || input.bounds.contains_key(&c) => {
                    report.note(format!("hook {at:#x}: replaces stock's call of {c:#x}"));
                }
                _ => report.fail("declared", format!("hook {at:#x}: stock has no call of a function there")),
            }
        }
        ranges.push(r);
    }
    let changed = Plan { ranges, ..Plan::default() };
    crate::scan::inbound(input, &changed, report);
    crate::drive::hooks(input, &changed, report);
    plan.slot = hooks;
    Ok(())
}

/// Adds the block's hooks to the patched stock functions of the stack bound. `units`: what each target needs.
pub(crate) fn patched(input: &Input, plan: &Plan, units: &[(u32, Summary)], out: &mut BTreeMap<u32, Patched>) {
    let mut sites: BTreeMap<u32, (u32, u32)> = BTreeMap::new();
    for h in &plan.slot {
        let Some((_, unit)) = units.iter().find(|u| u.0 == h.target) else { continue };
        let entry = function_of(input, h.at).map_or(h.at, |f| f.0);
        let p = out.entry(entry).or_default();
        let (hook, site) = sites.entry(entry).or_default();
        if h.function {
            p.replaced = true;
            *hook = unit.depth;
        } else {
            *site = (*site).max(unit.depth);
        }
        p.frames = hook.saturating_add(*site);
        p.runs.extend(&unit.runs);
    }
}
