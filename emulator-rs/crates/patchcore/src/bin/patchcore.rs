//! `patchcore build JOB.json` builds a patch as `patch.py` does; `patchcore probe` answers the
//! single rules on standard input, one JSON object a line. Both are for the comparison with Python.

use patchcore::apply::{apply, encode_bg_j, pad};
use patchcore::json::hex;
use patchcore::link::link;
use patchcore::lint::{frame_of, frames, register_lint, stored_register};
use patchcore::plan::{Build, filler, list, text_of};
use patchcore::stock::{Stock, barred, check_landing, displaced, stack_adjust};
use patchcore::tools::{Tools, section_size};
use patchcore::verdict::{Rows, inputs, verdict};
use patchcore::{CAVE, CAVE_END, Refused, Result, text};
use serde_json::{Value, json};
use std::io::{BufRead, Write};
use std::path::{Path, PathBuf};

fn cave_base(desc: &Value) -> Result<i64> {
    let base = desc.get("cave").and_then(Value::as_i64).unwrap_or(CAVE);
    if !(0x37_5000..CAVE_END).contains(&base) {
        return Err(Refused(format!("cave = {base:#x} is outside the zero stretch 0x375000..{CAVE_END:#x}")));
    }
    Ok(base)
}

fn built_json(b: &Build<'_>, built: &patchcore::apply::Built) -> Result<Value> {
    let (lint, notes) = register_lint(b, built)?;
    Ok(json!({
        "syms": built.linked.syms, "text": built.linked.text, "targets": b.targets, "rets": b.rets,
        "frames": frames(b, built)?, "lint": lint, "notes": notes,
    }))
}

fn run_job(job: &Value) -> Result<Value> {
    let path = |k: &str| text_of(job, k).map(PathBuf::from).ok_or_else(|| Refused(format!("job: missing '{k}'")));
    let (root, out, dir) = (path("root")?, path("out")?, path("dir")?);
    let desc = job.get("desc").ok_or_else(|| Refused("job: missing 'desc'".into()))?;
    std::fs::create_dir_all(&out)?;
    let tools = Tools { root: root.clone() };
    let cave = match job.get("cave").and_then(Value::as_i64) {
        Some(c) => c,
        None => cave_base(desc)?,
    };
    let stock = Stock::load(&root, &path("image")?)?;
    let mut b = Build {
        tools: &tools,
        stock: &stock,
        out,
        desc,
        cave,
        stubs: Vec::new(),
        hooks: Vec::new(),
        defs: Vec::new(),
        targets: Vec::new(),
        rets: Vec::new(),
    };
    for d in list(job, "defs") {
        if let (Some(k), Some(v)) = (d.get(0).and_then(Value::as_str), d.get(1).and_then(Value::as_i64)) {
            b.defs.push((k.to_owned(), v));
        }
    }
    for s in list(job, "stubs") {
        if let (Some(stem), Some(body)) = (s.get(0).and_then(Value::as_str), s.get(1).and_then(Value::as_str)) {
            b.add_stub(stem, body)?;
        }
    }
    let objs = b.build(&dir)?;
    let built = apply(&b, link(&b, &objs)?)?;
    let mut result = built_json(&b, &built)?.as_object().cloned().unwrap_or_default();
    if let Some(c) = job.get("check") {
        let vecs = list(c, "vecs");
        let rows = Rows { vecs, stock: list(c, "stock"), patched: list(c, "patched"), judged: list(c, "judged") };
        if !vecs.is_empty() {
            result.insert("inputs_stock".into(), inputs(&b, &built, vecs, false)?.into());
            result.insert("inputs_patched".into(), inputs(&b, &built, vecs, true)?.into());
        }
        result.insert("verdict".into(), verdict(&b, &built, &rows)?);
    }
    Ok(result.into())
}

fn build(job: &Path) -> Result<Value> {
    let job: Value = serde_json::from_str(&std::fs::read_to_string(job)?)?;
    Ok(match run_job(&job) {
        Ok(v) => json!({"ok": v}),
        Err(e) => json!({"error": e.0}),
    })
}

/// `displaced` (the addresses, or null) or `landing` (the refusal, or null) at one site.
fn site(stock: &Stock, root: &Path, name: &str, [entry, size, at, n]: [i64; 4]) -> Value {
    let tools = Tools { root: root.to_owned() };
    let Ok(code) = stock.decode(&tools, entry, size) else { return json!("decode failed") };
    if name == "displaced" {
        let found = displaced(&code, entry, at, n).ok();
        json!(found.map(|v| v.iter().map(|i| i.addr).collect::<Vec<_>>()))
    } else {
        json!(check_landing(&code, entry, at, n).err().map(|e| e.0))
    }
}

fn probe(q: &Value, stock: Option<&Stock>, root: &Path) -> Value {
    let arg = |i: usize| q.get("a").and_then(|a| a.get(i)).unwrap_or(&Value::Null);
    let s = |i: usize| arg(i).as_str().unwrap_or_default();
    let n = |i: usize| arg(i).as_i64().unwrap_or(0);
    let some = |i: usize| arg(i).as_str().filter(|v| !v.is_empty());
    let name = q.get("fn").and_then(Value::as_str).unwrap_or_default();
    match name {
        "barred" => json!(barred(s(0))),
        "branch_target" => json!(text::branch_target(s(0), s(1))),
        "is_pc_relative" => json!(text::is_pc_relative(s(0))),
        "written_register" => json!(text::written_register(s(0), s(1))),
        "stored_register" => json!(stored_register(s(0))),
        "stack_adjust" => json!(stack_adjust(s(0))),
        "frame_of" => json!(frame_of(s(0), s(1))),
        "unrelocated_branches" => json!(text::unrelocated_branches(s(0))),
        "parse_decode" => text::parse_decode(s(0)).iter().map(|i| json!([i.addr, i.len, i.op, i.args])).collect(),
        "nm" => s(0).lines().filter_map(text::nm_line).map(|l| json!([l.0, l.1, l.2, l.3])).collect(),
        "section_size" => json!(section_size(s(0), s(1))),
        "expect_lines" => json!(text::expect_lines(s(0))),
        "filler" => json!(filler(n(0))),
        "pad" => json!(pad(&vec![0x11; n(0) as usize], n(1) as usize).ok().map(|b| hex(&b))),
        "bg_j" => json!(encode_bg_j(n(0), n(1)).ok().map(|b| hex(&b))),
        "glue" => {
            let params: Vec<(String, String)> = serde_json::from_value(arg(2).clone()).unwrap_or_default();
            json!(text::glue(s(0), s(1), &params, some(3), some(4)))
        }
        "prototype" => json!(stock.and_then(|st| {
            let tools = Tools { root: PathBuf::new() };
            let desc = json!({});
            let b = Build {
                tools: &tools,
                stock: st,
                out: PathBuf::new(),
                desc: &desc,
                cave: CAVE,
                stubs: Vec::new(),
                hooks: Vec::new(),
                defs: Vec::new(),
                targets: Vec::new(),
                rets: Vec::new(),
            };
            b.prototype(arg(0), Some(arg(1))).ok()
        })),
        "containing" => json!(stock.and_then(|st| st.containing(n(0)).ok())),
        "address" => json!(stock.and_then(|st| st.address(arg(0)).ok())),
        "displaced" | "landing" => stock.map_or(Value::Null, |st| site(st, root, name, [n(0), n(1), n(2), n(3)])),
        other => json!({"unknown": other}),
    }
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let run = || -> Result<()> {
        let mut out = std::io::stdout().lock();
        match args.iter().map(String::as_str).collect::<Vec<_>>().as_slice() {
            ["build", job] => writeln!(out, "{}", build(Path::new(job))?)?,
            ["probe", rest @ ..] => {
                let stock = match rest {
                    [root, image] => Some(Stock::load(Path::new(root), Path::new(image))?),
                    _ => None,
                };
                let root = Path::new(rest.first().copied().unwrap_or("."));
                for line in std::io::stdin().lock().lines() {
                    let q: Value = serde_json::from_str(&line?)?;
                    writeln!(out, "{}", probe(&q, stock.as_ref(), root))?;
                }
            }
            _ => return Err(Refused("usage: patchcore build JOB.json | probe [ROOT IMAGE]".into())),
        }
        Ok(())
    };
    match run() {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("error: {e}");
            std::process::ExitCode::from(2)
        }
    }
}
