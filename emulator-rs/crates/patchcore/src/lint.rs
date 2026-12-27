//! Stack frames, register use of the patch, and the stock helpers left alone.

use crate::apply::Built;
use crate::plan::{Build, list, text_of};
use crate::stock::{Stock, number};
use crate::text::{Insn, expect_lines, written_register};
use crate::{Result, refuse};
use serde_json::Value;
use std::collections::BTreeSet;

const CALLEE_SAVED: std::ops::Range<i64> = 10..23;

fn cave_decode(b: &Build<'_>, code: &[u8], at: i64, offset: i64, count: i64) -> Result<Vec<Insn>> {
    let tmp = b.out.join("cave_decode.bin");
    std::fs::write(&tmp, code)?;
    let mut v = b.tools.decode(&tmp, offset, at, count)?;
    v.retain(|i| i.addr < at + count);
    Ok(v)
}

fn cave_functions(built: &Built) -> impl Iterator<Item = &(String, (i64, i64))> {
    built.linked.syms.iter().filter(|(n, (_, size))| *size != 0 && built.linked.text.contains(n))
}

/// Largest stack adjustment of each cave symbol.
///
/// # Errors
/// When the decoder fails.
pub fn frames(b: &Build<'_>, built: &Built) -> Result<Vec<(String, i64)>> {
    let mut out = Vec::new();
    if built.linked.code.is_empty() {
        return Ok(out);
    }
    for (name, (addr, size)) in cave_functions(built) {
        let code = cave_decode(b, &built.linked.code, *addr, addr - b.cave, *size)?;
        let total = code.iter().filter_map(|i| frame_of(&i.op, &i.args)).max().unwrap_or(0);
        out.push((name.clone(), total));
    }
    Ok(out)
}

/// The frame size of a `b?.addi r1,-N`.
#[must_use]
pub fn frame_of(op: &str, args: &str) -> Option<i64> {
    if !matches!(op, "bt.addi" | "bn.addi" | "bg.addi") {
        return None;
    }
    let rest = args.strip_prefix("r1,")?;
    let rest = rest.strip_prefix("r1,").unwrap_or(rest).strip_prefix('-')?;
    let end = match rest.strip_prefix("0x") {
        Some(h) => 2 + h.find(|c: char| !matches!(c, '0'..='9' | 'a'..='f')).unwrap_or(h.len()),
        None => rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len()),
    };
    number(rest.get(..end)?)
}

/// The register a `.sw` stores: the trailing `,rN`.
#[must_use]
pub fn stored_register(args: &str) -> Option<i64> {
    let (_, last) = args.rsplit_once(',')?;
    let digits = last.trim_start().strip_prefix('r')?;
    digits.bytes().all(|b| b.is_ascii_digit()).then(|| digits.parse().ok())?
}

/// r10..r22 a function writes and never stores.
#[must_use]
pub fn lost_registers(code: &[Insn]) -> Vec<i64> {
    let saved: BTreeSet<i64> = code
        .iter()
        .filter(|i| i.op.split('.').count() > 1 && i.op.rsplit('.').next() == Some("sw"))
        .filter_map(|i| stored_register(&i.args))
        .collect();
    let written: BTreeSet<i64> =
        code.iter().filter_map(|i| written_register(&i.op, &i.args)).filter(|r| CALLEE_SAVED.contains(r)).collect();
    written.difference(&saved).copied().collect()
}

/// New code of one instruction patch (without the jump back).
fn site_code(b: &Build<'_>, built: &Built, at: i64) -> Result<Vec<Insn>> {
    let name = format!("site_{at:x}");
    if let Some((_, (addr, size))) = built.linked.syms.iter().find(|(s, _)| *s == name) {
        let mut v = cave_decode(b, &built.linked.code, *addr, addr - b.cave, *size)?;
        v.pop();
        return Ok(v);
    }
    let Some((poke, _)) = built.hooks.iter().find(|(p, _)| p.addr == at) else {
        refuse!("no hook at {at:#x}");
    };
    let bytes: Vec<u8> =
        (0..poke.new.len() / 2).filter_map(|i| u8::from_str_radix(poke.new.get(2 * i..2 * i + 2)?, 16).ok()).collect();
    let tmp = b.out.join("cave_decode.bin");
    std::fs::write(&tmp, bytes)?;
    b.tools.decode(&tmp, 0, at, i64::try_from(poke.new.len() / 2).unwrap_or(0))
}

/// `(problems, notes)` of the static register check.
///
/// # Errors
/// When the decoder fails.
pub fn register_lint(b: &Build<'_>, built: &Built) -> Result<(Vec<String>, Vec<String>)> {
    let (mut problems, mut notes) = (Vec::new(), Vec::new());
    for (name, (addr, size)) in cave_functions(built) {
        if name.starts_with("orig_") || name.starts_with("site_") {
            continue;
        }
        let code = cave_decode(b, &built.linked.code, *addr, addr - b.cave, *size)?;
        problems.extend(lost_registers(&code).into_iter().map(|r| format!("{name}: writes r{r} and never saves it")));
    }
    for p in list(b.desc, "instructions") {
        let Some(at) = p.get("at").and_then(Value::as_i64) else { continue };
        let (entry, size) = b.stock.containing(at)?;
        let old = b.stock.decode(b.tools, entry, size)?;
        let want = expect_lines(text_of(p, "expect").unwrap_or_default()).len();
        let Some(start) = old.iter().position(|c| c.addr == at) else {
            refuse!("{at:#x} is not an instruction boundary");
        };
        let regs = |v: &mut dyn Iterator<Item = &Insn>| -> BTreeSet<i64> {
            v.filter_map(|c| written_register(&c.op, &c.args)).collect()
        };
        let before = regs(&mut old.iter().skip(start).take(want));
        let new = regs(&mut site_code(b, built, at)?.iter());
        let declared: BTreeSet<i64> =
            list(p, "clobbers").iter().filter_map(|r| r.as_str()?.trim_start_matches('r').parse().ok()).collect();
        for r in new.difference(&before).filter(|r| !declared.contains(r) && **r != 0) {
            if CALLEE_SAVED.contains(r) {
                problems.push(format!(
                    "{at:#x}: the new code writes r{r} (callee-saved), the replaced instructions do not"
                ));
            } else {
                notes.push(format!("{at:#x}: r{r}"));
            }
        }
    }
    Ok((problems, notes))
}

/// `{address: name}` of the runtime helpers whose bytes the patch leaves alone.
#[must_use]
pub fn stock_helpers(stock: &Stock, runtime_ld: &str, written: &[(i64, i64)]) -> Vec<(i64, String)> {
    let mut out = Vec::new();
    for part in runtime_ld.split("PROVIDE(").skip(1) {
        let Some((inner, _)) = part.split_once(')') else { continue };
        let Some((name, value)) = inner.split_once(" = 0x") else { continue };
        let Ok(a) = i64::from_str_radix(value, 16) else { continue };
        let size = stock.size(a);
        if size != 0 && !written.iter().any(|&(lo, hi)| lo < a + size && a < hi) {
            crate::plan::upsert(&mut out, a, name.to_owned());
        }
    }
    out
}
