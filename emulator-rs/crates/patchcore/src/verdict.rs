//! The verdict of the vector check (`patch.check_vectors`), from the trace rows.
//!
//! Vector generation, running the traces and a recipe's `judge` script stay in Python; their
//! results come in as data.

use crate::apply::Built;
use crate::lint::{frames, register_lint, stock_helpers};
use crate::plan::{Build, list, text_of, upsert};
use crate::{HEAP_BASE, HEAP_WORD, Refused, Result};
use serde_json::{Map, Value, json};

/// What the check needs from the Python side.
#[derive(Debug, Default)]
pub struct Rows<'a> {
    /// The vectors.
    pub vecs: &'a [Value],
    /// Trace rows of the stock runs.
    pub stock: &'a [Value],
    /// Trace rows of the patched runs.
    pub patched: &'a [Value],
    /// Problems of the recipe's `judge`.
    pub judged: &'a [Value],
}

fn int(v: &Value, key: &str) -> i64 {
    v.get(key).and_then(Value::as_i64).unwrap_or(0)
}

/// The fault text of a row; None when it did not fault.
fn fault(row: &Value) -> Option<&str> {
    text_of(row, "fault")
}

fn shown(v: &Value) -> String {
    v.as_str().map_or_else(|| v.to_string(), str::to_owned)
}

/// The three kinds of event a row is compared by.
#[must_use]
pub fn kinds<'a>(row: &'a Value, ours: &[(i64, i64)], helpers: &[i64]) -> [Vec<&'a Value>; 3] {
    let mut out: [Vec<&Value>; 3] = Default::default();
    for e in list(row, "events") {
        let tag = e.get(0).and_then(Value::as_str).unwrap_or_default();
        let at = e.get(1).and_then(Value::as_i64).unwrap_or(0);
        if matches!(tag, "W" | "R") && ours.iter().any(|&(lo, hi)| lo <= at && at < hi) {
            continue;
        }
        let slot = match tag {
            "MR" | "MW" => 0,
            "W" => 1,
            "C" | "C?" if !helpers.contains(&at) => 2,
            _ => continue,
        };
        if let Some(v) = out.get_mut(slot) {
            v.push(e);
        }
    }
    out
}

const KINDS: [&str; 3] = ["register accesses", "RAM stores", "calls out"];

struct Context {
    helpers: Vec<(i64, String)>,
    ours: [(i64, i64); 2],
    allowance: i64,
    result_may_differ: bool,
}

#[derive(Default)]
struct Found {
    abi: Vec<String>,
    stack: Vec<String>,
    differ: Vec<String>,
    broken: Vec<String>,
    faults: usize,
    depths: Vec<(i64, i64)>,
}

fn context(b: &Build<'_>, built: &Built) -> Result<Context> {
    let written: Vec<(i64, i64)> =
        built.pokes.iter().map(|p| (p.addr, p.addr + i64::try_from(p.new.len() / 2).unwrap_or(0))).collect();
    let runtime = std::fs::read_to_string(b.tools.root.join("compiler/patchkit/stock_runtime.ld"))?;
    let code = i64::try_from(built.linked.code.len()).unwrap_or(0);
    let heap = b.desc.get("reserve_heap").and_then(Value::as_i64).unwrap_or(HEAP_BASE);
    let check = b.desc.get("check");
    Ok(Context {
        helpers: stock_helpers(b.stock, &runtime, &written),
        ours: [(b.cave, b.cave + code), (HEAP_BASE, heap)],
        allowance: frames(b, built)?.iter().map(|f| f.1).sum::<i64>() + 64,
        result_may_differ: check.and_then(|c| c.get("result")).and_then(Value::as_str) == Some("differs"),
    })
}

/// The runner's input for every vector, stock or patched (`full` in `check_vectors`).
///
/// # Errors
/// When a vector names a function that is not patched, or a tool fails.
pub fn inputs(b: &Build<'_>, built: &Built, vecs: &[Value], patched: bool) -> Result<Vec<Value>> {
    let ctx = context(b, built)?;
    let cave = ctx.ours[0];
    let pokes: Vec<Value> = built
        .pokes
        .iter()
        .filter(|p| patched && p.addr != HEAP_WORD)
        .map(|p| json!({"addr": p.addr, "old": p.old, "hex": p.new}))
        .collect();
    let callees: Map<String, Value> =
        ctx.helpers.iter().filter(|h| h.1 == "memcpy").map(|h| (h.0.to_string(), json!({"writes": [0, 2]}))).collect();
    vecs.iter()
        .map(|v| {
            let entry = int(v, "entry");
            let Some(size) = b.targets.iter().find(|t| t.0 == entry).map(|t| t.1) else {
                return Err(Refused(format!("vector for {entry:#x}, which is not patched")));
            };
            let mut ranges = vec![json!([entry, entry + size])];
            if patched && !built.linked.code.is_empty() {
                ranges.push(json!([cave.0, cave.1]));
            }
            let mut out = v.as_object().cloned().unwrap_or_default();
            out.insert("ranges".into(), ranges.into());
            out.insert("pokes".into(), pokes.clone().into());
            out.insert("callees".into(), callees.clone().into());
            Ok(out.into())
        })
        .collect()
}

fn one(b: &Build<'_>, ctx: &Context, v: &Value, x: &Value, y: &Value, out: &mut Found) -> Result<()> {
    let name = text_of(v, "name").unwrap_or_default();
    let new_abi = list(y, "abi").iter().filter(|a| !list(x, "abi").contains(a));
    out.abi.extend(new_abi.map(|a| format!("{name}: {}", shown(a))));
    let old: Vec<&Value> = list(x, "stack").iter().filter_map(|s| s.get("kind")).collect();
    for s in list(y, "stack").iter().filter(|s| s.get("kind").is_none_or(|k| !old.contains(&k))) {
        out.stack.push(format!("{name}: {} at {:#x}", s.get("kind").map(shown).unwrap_or_default(), int(s, "pc")));
    }
    let helpers: Vec<i64> = ctx.helpers.iter().map(|h| h.0).collect();
    let (a, c) = (kinds(x, &ctx.ours, &helpers), kinds(y, &ctx.ours, &helpers));
    let mut bad: Vec<String> =
        KINDS.iter().zip(a.iter().zip(&c)).filter(|(_, (a, c))| a != c).map(|(k, _)| (*k).to_owned()).collect();
    let entry = int(v, "entry");
    let ret = b.rets.iter().find(|r| r.0 == entry).map(|r| r.1.as_str());
    let has_result = ret.is_some_and(|r| !matches!(r, "void" | ""));
    let (fx, fy) = (fault(x), fault(y));
    if has_result && x.get("r3") != y.get("r3") {
        bad.push("result".into());
        if !(ctx.result_may_differ || fx.is_some() || fy.is_some()) {
            out.broken.push(format!(
                "{name}: result {:#x} -> {:#x} (`[check] result = \"differs\"` if meant)",
                int(x, "r3"),
                int(y, "r3")
            ));
        }
    }
    if let (Some(f), None) = (fy, fx) {
        let may = v.get("may_not_return").and_then(Value::as_bool).unwrap_or(false);
        if !(may && f.starts_with("no return")) {
            out.broken.push(format!("{name}: fault only with the patch ({f})"));
        }
    }
    let mut deepest = 0;
    for e in list(y, "events") {
        let tag = e.get(0).and_then(Value::as_str).unwrap_or_default();
        let at = e.get(1).and_then(Value::as_i64).unwrap_or(0);
        if !(matches!(tag, "C" | "C?") && helpers.contains(&at)) {
            continue;
        }
        let depth = match out.depths.iter().find(|d| d.0 == at) {
            Some(d) => d.1,
            None => b.stock.stack_depth(b.tools, at, &mut Vec::new())?,
        };
        upsert(&mut out.depths, at, depth);
        deepest = deepest.max(depth);
    }
    let allowed = ctx.allowance + deepest;
    let (hx, hy) = (int(x, "highwater"), int(y, "highwater"));
    if hy - hx > allowed {
        out.broken.push(format!("{name}: stack {hy} bytes deep, stock {hx}, patch frames allow {allowed} more"));
    }
    if fx.is_some() != fy.is_some() {
        let none = "None";
        bad.push(format!("fault (stock {}, patched {})", fx.unwrap_or(none), fy.unwrap_or(none)));
    }
    if !bad.is_empty() {
        out.differ.push(format!("{name}: {}", bad.join(", ")));
    }
    out.faults += usize::from(fx.is_some() && fy.is_some());
    Ok(())
}

fn first(v: &[String]) -> Vec<&String> {
    v.iter().take(5).collect()
}

/// The `vectors` object of `report.json`.
///
/// # Errors
/// When a tool fails.
pub fn verdict(b: &Build<'_>, built: &Built, rows: &Rows<'_>) -> Result<Value> {
    if rows.vecs.is_empty() {
        return Ok(json!({"status": "not checked",
            "reason": "no vectors: the walk never calls the patched function; add [[vector]] or a check script"}));
    }
    if rows.stock.len() != rows.vecs.len() || rows.patched.len() != rows.vecs.len() {
        return Err(Refused("one trace row per vector is needed".into()));
    }
    let uncovered: Vec<String> = b
        .targets
        .iter()
        .filter(|t| !rows.vecs.iter().any(|v| int(v, "entry") == t.0))
        .map(|t| format!("{:#x}", t.0))
        .collect();
    let ctx = context(b, built)?;
    let mut f = Found::default();
    for ((v, x), y) in rows.vecs.iter().zip(rows.stock).zip(rows.patched) {
        one(b, &ctx, v, x, y, &mut f)?;
    }
    let expect = b.desc.get("check").and_then(|c| c.get("behaviour")).and_then(Value::as_str).unwrap_or("same");
    let (mut problems, notes) = register_lint(b, built)?;
    problems.append(&mut f.broken);
    if expect == "same" {
        problems.extend(f.differ.iter().cloned());
    }
    problems.extend(rows.judged.iter().map(shown));
    Ok(report(rows, expect, &f, &problems, &uncovered, &notes))
}

fn report(
    rows: &Rows<'_>,
    expect: &str,
    f: &Found,
    problems: &[String],
    uncovered: &[String],
    notes: &[String],
) -> Value {
    let n = rows.vecs.len();
    let ok = f.abi.is_empty() && f.stack.is_empty() && problems.is_empty() && uncovered.is_empty() && f.faults < n;
    let sum = |r: &[Value]| r.iter().map(|x| int(x, "steps")).sum::<i64>();
    let high = |r: &[Value]| r.iter().map(|x| int(x, "highwater")).max().unwrap_or(0);
    let (sx, sy) = (sum(rows.stock), sum(rows.patched));
    #[allow(clippy::cast_precision_loss)] // as Python divides
    let change = format!("{:.1}", (sy - sx) as f64 / n as f64).parse::<f64>().unwrap_or(0.0);
    json!({"status": if ok { "pass" } else { "FAIL" }, "vectors": n, "faulted_in_both": f.faults, "expected_behaviour": expect,
        "vectors_differing": f.differ.len(), "abi_violations": first(&f.abi), "stack_violations": first(&f.stack),
        "problems": first(problems), "functions_without_vectors": uncovered, "site_registers_newly_written": notes,
        "stack_highwater_stock": high(rows.stock), "stack_highwater_patched": high(rows.patched),
        "instructions_stock": sx, "instructions_patched": sy, "instructions_per_vector_change": change})
}
