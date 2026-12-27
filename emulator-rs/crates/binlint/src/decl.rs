//! What may change, derived from the description and the stock bytes (not from anything `patch.py` wrote): the replaced
//! ranges, the unit of code at each, the author's branch targets, and the declarations of `[lint]`.

use crate::input::{Input, Target, field, number, numbers};
use crate::step::{Code, decode_at};
use emu_aeon_decode::{BranchInsn, Insn};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

/// How a replaced range is entered and left.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Kind {
    /// The range starts a stock function: the new code obeys the function ABI.
    Function,
    /// The range is inside a function: control leaves at its end with the frame as it was.
    Site,
    /// Bytes outside any function: data, not executed.
    Data,
}

/// One declared range of stock bytes.
#[derive(Clone, Debug)]
pub(crate) struct Range {
    pub(crate) start: u32,
    pub(crate) end: u32,
    pub(crate) kind: Kind,
    /// Branch targets the replaced stock instructions had (the new code may keep them).
    pub(crate) old_targets: BTreeSet<u32>,
    /// Registers the replaced instructions write, and those declared with `clobbers`.
    pub(crate) may_write: BTreeSet<u8>,
    /// Starts of the stock instructions strictly inside: what a jump table could hold.
    pub(crate) inner: BTreeSet<u32>,
    /// The replaced instructions return from the function.
    pub(crate) returns: bool,
    /// Targets the author wrote as numbers or stock names in the assembly.
    pub(crate) intended: Vec<(u32, String)>,
}

/// The declarations.
#[derive(Debug, Default)]
pub(crate) struct Plan {
    pub(crate) ranges: Vec<Range>,
    /// Our own code and RAM: `[start, end)`.
    pub(crate) own: (u32, u32),
    /// Declared places outside it that may be written.
    pub(crate) writes: Vec<(u32, u32)>,
    /// `(start, end, why)`: RAM no store may touch, declared or not (`ram.rs`).
    pub(crate) forbidden: Vec<(u32, u32, String)>,
    pub(crate) spr_write: BTreeSet<u32>,
    pub(crate) spr_read: BTreeSet<u32>,
    /// Hooked stock entries that our code may call again while already inside them.
    pub(crate) reentry: BTreeSet<u32>,
    /// Stock entries the description names that the symbol table does not list; stock itself calls each.
    pub(crate) entries: BTreeSet<u32>,
    /// Indirect calls with an unknown target are allowed.
    pub(crate) indirect: bool,
    pub(crate) body_call: Option<crate::bodycall::BodyCall>,
    /// Module body: `(load address, bytes)`.
    pub(crate) module: Option<(u32, Vec<u8>)>,
    pub(crate) entry: Option<u32>,
    /// The hooks slot code writes (`slot.rs`).
    pub(crate) slot: Vec<crate::slot::Hook>,
}

const HEADER: usize = 32;

fn address(input: &Input, v: &Value) -> Result<u32, String> {
    if let Some(name) = v.as_str().filter(|s| !s.starts_with("0x")) {
        let name = name.trim_start_matches("stock_");
        return input.names.get(name).copied().ok_or_else(|| format!("unknown stock name {name:?}"));
    }
    number(v).ok_or_else(|| format!("not an address: {v}"))
}

/// The bytes of the function at `entry`: its listed size, or up to the next listed entry when the table has none.
pub(crate) fn extent(input: &Input, entry: u32) -> u32 {
    match input.bounds.get(&entry).copied() {
        Some(0) | None => input.bounds.range(entry + 1..).next().map_or(0, |(&next, _)| (next - entry).min(0x4000)),
        Some(size) => size,
    }
}

/// The function of the stock table around `addr`.
pub(crate) fn function_of(input: &Input, addr: u32) -> Option<(u32, u32)> {
    let (&entry, _) = input.bounds.range(..=addr).next_back()?;
    let size = extent(input, entry);
    (addr < entry.saturating_add(size)).then_some((entry, size))
}

fn stock_code(input: &Input) -> Code<'_> {
    Code { base: input.base, bytes: &input.stock }
}

/// The range of whole stock instructions from `start` that covers `len` bytes.
pub(crate) fn range(input: &Input, start: u32, len: u32) -> Result<Range, String> {
    let kind = match function_of(input, start) {
        Some((entry, _)) if entry == start => Kind::Function,
        Some(_) => Kind::Site,
        None => Kind::Data,
    };
    let mut r = Range {
        start,
        end: start + len,
        kind,
        old_targets: BTreeSet::new(),
        may_write: BTreeSet::new(),
        inner: BTreeSet::new(),
        returns: false,
        intended: Vec::new(),
    };
    let Some((entry, size)) = function_of(input, start) else { return Ok(r) };
    let mut pc = entry;
    while pc < entry + size && pc < start + len {
        let (insn, n) = decode_at(&stock_code(input), pc).ok_or_else(|| format!("cannot decode stock at {pc:#x}"))?;
        let next = pc + n as u32;
        if pc < start && next > start {
            return Err(format!("{start:#x} is inside the stock instruction at {pc:#x}"));
        }
        if pc > start {
            r.inner.insert(pc);
        }
        if pc >= start {
            r.returns |= matches!(insn, Insn::Branch(BranchInsn::JumpReg { link: false, .. }));
            r.may_write.extend(emu_aeon_decode::reg_use(&insn).writes);
            r.old_targets.extend(crate::step::target(&insn));
            r.end = r.end.max(next);
        }
        pc = next;
    }
    if start + len > entry + size {
        return Err(format!("the change at {start:#x} runs past the end of the function at {entry:#x}"));
    }
    Ok(r)
}

/// Bytes of the first whole instructions from `entry` that cover a 4-byte jump.
fn hook(input: &Input, entry: u32) -> Result<Range, String> {
    let r = range(input, entry, 4)?;
    if r.kind == Kind::Function { Ok(r) } else { Err(format!("{entry:#x} is not a stock function entry")) }
}

/// Branch targets written as `stock_name` or a (hexadecimal) number in patch assembly.
fn intended(input: &Input, asm: &str) -> Vec<(u32, String)> {
    let mut out = Vec::new();
    for line in asm.split(['\n', ';']) {
        let line = line.split('#').next().unwrap_or("");
        let mut words = line.split_whitespace();
        let Some(mut op) = words.next() else { continue };
        if op.ends_with(':') {
            let Some(next) = words.next() else { continue };
            op = next;
        }
        let tail = op.split_once('.').map_or(op, |p| p.1);
        if !(tail == "j" || tail == "jal" || (tail.starts_with('b') && tail != "bitrev")) {
            continue;
        }
        let rest = words.collect::<String>();
        let last = rest.rsplit(',').next().unwrap_or("").trim();
        let want = match last.strip_prefix("stock_") {
            Some(name) => input.names.get(name).copied(),
            None if last.starts_with(|c: char| c.is_ascii_digit()) => number(&Value::from(last)),
            None => None,
        };
        if let Some(want) = want {
            out.push((want, format!("{op} {rest}")));
        }
    }
    out
}

fn description(input: &Input, plan: &mut Plan) -> Result<(), String> {
    let d = &input.desc;
    for key in ["replace", "wrap"] {
        for item in d[key].as_array().into_iter().flatten() {
            plan.ranges.push(hook(input, address(input, field(item, "function"))?)?);
        }
    }
    for item in field(d, "instructions").as_array().into_iter().flatten() {
        let at = address(input, field(item, "at"))?;
        let lines =
            field(item, "expect").as_str().unwrap_or("").split(['\n', ';']).filter(|l| !l.trim().is_empty()).count();
        let mut pc = at;
        for _ in 0..lines.max(1) {
            pc += decode_at(&stock_code(input), pc).ok_or_else(|| format!("cannot decode stock at {pc:#x}"))?.1 as u32;
        }
        let mut r = range(input, at, pc - at)?;
        if r.kind == Kind::Function {
            r.kind = Kind::Site;
        }
        r.intended = intended(input, field(item, "asm").as_str().unwrap_or(""));
        for c in field(item, "clobbers").as_array().into_iter().flatten().filter_map(Value::as_str) {
            r.may_write.extend(c.trim_start_matches('r').parse::<u8>().ok());
        }
        plan.ranges.push(r);
    }
    // Byte recipes: `edits = [{addr or offset, old, new}]`.
    for item in field(d, "edits").as_array().into_iter().flatten() {
        let at = match number(field(item, "offset")) {
            Some(offset) => input.base + offset,
            None => address(input, field(item, "addr"))?,
        };
        let len = field(item, "old").as_str().map_or(0, |s| s.len() as u32 / 2);
        plan.ranges.push(range(input, at, len)?);
    }
    Ok(())
}

fn lint(input: &Input, plan: &mut Plan) -> Result<(), String> {
    let l = field(&input.desc, "lint");
    for w in field(&input.policy, "writes").as_array().into_iter().chain(field(l, "writes").as_array()).flatten() {
        let at = address(input, field(w, "addr"))?;
        let len = number(field(w, "len")).unwrap_or(1);
        plan.writes.push((at, at.saturating_add(len)));
    }
    for v in [&input.policy, l] {
        plan.spr_write.extend(numbers(field(v, "spr_write")));
        plan.spr_read.extend(numbers(field(v, "spr_read")));
    }
    for v in field(l, "reentry").as_array().into_iter().flatten() {
        plan.reentry.insert(address(input, v)?);
    }
    plan.indirect = field(l, "indirect").as_bool().unwrap_or(false);
    // Routines the loader gives modules: outside the application, so no stock call can vouch for them.
    if plan.module.is_some() {
        for e in field(&input.policy, "module_entries").as_array().into_iter().flatten() {
            plan.entries.insert(address(input, field(e, "addr"))?);
        }
    }
    for v in field(l, "entries").as_array().into_iter().flatten() {
        let at = address(input, v)?;
        // Slot code is built against more of stock than the symbol table lists: the function index vouches there too.
        let indexed = matches!(input.target, Target::Slot(_)) && input.bounds.contains_key(&at);
        if !(indexed || stock_calls(input, at)) {
            return Err(format!("`lint.entries`: no listed stock function calls {at:#x}"));
        }
        plan.entries.insert(at);
    }
    Ok(())
}

/// Whether a listed stock function calls `at`.
fn stock_calls(input: &Input, at: u32) -> bool {
    input.functions.keys().any(|&entry| {
        let mut pc = entry;
        while pc < entry.saturating_add(extent(input, entry)) {
            let Some((insn, n)) = decode_at(&stock_code(input), pc) else { break };
            if crate::step::target(&insn) == Some(at) && crate::step::is_call(&insn) {
                return true;
            }
            pc += n as u32;
        }
        false
    })
}

fn module(file: &[u8], plan: &mut Plan) -> Result<(), String> {
    let word = |at: usize| file.get(at..at + 4).and_then(|b| b.try_into().ok()).map(u32::from_le_bytes);
    let (Some(b"AEMD"), Some(load), Some(len), Some(entry)) = (file.get(..4), word(12), word(16), word(20)) else {
        return Err("not a module file (no AEMD header)".into());
    };
    let body = file.get(HEADER..HEADER + len as usize).ok_or("module body is shorter than its header says")?;
    if entry >= len {
        return Err("module entry is outside its body".into());
    }
    plan.own = (load, load + len);
    plan.module = Some((load, body.to_vec()));
    plan.entry = Some(load + entry);
    Ok(())
}

/// Builds the plan.
pub(crate) fn plan(input: &Input) -> Result<Plan, String> {
    let mut plan = Plan::default();
    match &input.target {
        Target::Module(file) => module(file, &mut plan)?,
        Target::Slot(file) => crate::slot::body(file, &mut plan)?,
        Target::Patched(p) => {
            if p.len() != input.stock.len() {
                return Err(format!("patched image is {} bytes, stock {}", p.len(), input.stock.len()));
            }
            let cave = numbers(field(&input.policy, "cave"));
            let &[start, end] = cave.as_slice() else { return Err("policy: cave = [start, end]".into()) };
            plan.own = (start, end);
            description(input, &mut plan)?;
        }
    }
    lint(input, &mut plan)?;
    crate::bodycall::declare(input, &mut plan)?;
    crate::ram::plan(input, &mut plan)?;
    let mut by_start = BTreeMap::new();
    for r in std::mem::take(&mut plan.ranges) {
        if let Some(old) = by_start.insert(r.start, r) {
            return Err(format!("two changes declared at {:#x}", old.start));
        }
    }
    plan.ranges = by_start.into_values().collect();
    Ok(plan)
}
