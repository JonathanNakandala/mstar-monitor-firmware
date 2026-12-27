//! The readable form of an `emu.trust/1` document.

use serde_json::Value;
use std::fmt::Write;

/// The most lines per list in the text (the JSON has all).
const SHOWN: usize = 40;

fn n(v: &Value, k: &str) -> u64 {
    v.get(k).and_then(Value::as_u64).unwrap_or(0)
}

fn s<'a>(v: &'a Value, k: &str) -> &'a str {
    v.get(k).and_then(Value::as_str).unwrap_or("")
}

fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] {
    v.get(k).and_then(Value::as_array).map_or(&[], Vec::as_slice)
}

fn flag(v: &Value, k: &str) -> bool {
    v.get(k).and_then(Value::as_bool).unwrap_or(false)
}

/// A titled list, cut after [`SHOWN`] lines.
fn section(out: &mut String, title: &str, items: &[&Value], line: impl Fn(&Value) -> String) {
    let _ = writeln!(out, "\n{title} ({})", items.len());
    for v in items.iter().take(SHOWN) {
        let _ = writeln!(out, "  {}", line(v));
    }
    if items.len() > SHOWN {
        let _ = writeln!(out, "  ... {} more in the JSON", items.len() - SHOWN);
    }
}

fn read_line(v: &Value) -> String {
    let value = v.get("value").and_then(Value::as_u64).map_or_else(|| "-".to_owned(), |x| format!("{x:#x}"));
    let vary = if flag(v, "values_vary") { " (varies)" } else { "" };
    let place = if flag(v, "in_range") { "in range" } else { "callee" };
    format!(
        "{:#010x}/{} = {value}{vary} x{} [{} {}] at {:#x} ({place}): {}; {}",
        n(v, "address"),
        n(v, "size"),
        n(v, "count"),
        s(v, "kind"),
        s(v, "grade"),
        n(v, "pc"),
        s(v, "why"),
        s(v, "row")
    )
}

fn head(out: &mut String, doc: &Value) {
    let sum = doc.get("summary").cloned().unwrap_or(Value::Null);
    let _ = writeln!(out, "trust report ({}): {}", s(doc, "board"), s(doc, "verdict"));
    let _ = writeln!(
        out,
        "executed {}/{} instructions of the ranges ({} entries, {} instructions in scope); branches: {} both ways, {} one \
         way, {} never, of {}",
        n(&sum, "insns_executed"),
        n(&sum, "insns_total"),
        n(&sum, "entries"),
        n(&sum, "instructions_in_scope"),
        n(&sum, "branches_both_ways"),
        n(&sum, "branches_one_way"),
        n(&sum, "branches_never"),
        n(&sum, "branches_total")
    );
    let _ = writeln!(
        out,
        "{} assumed or made-up inputs, {} register writes nothing consumes, {} hooked calls{}",
        n(&sum, "assumed_reads"),
        n(&sum, "latched_writes"),
        n(&sum, "hooked_calls"),
        if flag(&sum, "truncated") { " (TRUNCATED: a table filled up)" } else { "" }
    );
    for r in list(doc, "ranges_detail") {
        let never: Vec<String> = list(r, "never_executed")
            .iter()
            .take(8)
            .map(|p| {
                let at = |i| p.get(i).and_then(Value::as_u64).unwrap_or(0);
                format!("{:#x}..{:#x}", at(0), at(1))
            })
            .collect();
        let _ = writeln!(
            out,
            "range {:#x}..{:#x}: {}/{} instructions, first instruction run {} times; never run: {}",
            n(r, "lo"),
            n(r, "hi"),
            n(r, "insns_executed"),
            n(r, "insns_total"),
            n(r, "first_insn_count"),
            if never.is_empty() { "none".to_owned() } else { never.join(" ") }
        );
    }
}

pub(super) fn text(doc: &Value) -> String {
    let mut out = String::new();
    head(&mut out, doc);
    let all = |k| list(doc, k).iter().collect::<Vec<_>>();
    section(&mut out, "branches", &all("branches"), |v| {
        format!("{:#x} {}: taken {}, not taken {}", n(v, "pc"), s(v, "text"), n(v, "taken"), n(v, "not_taken"))
    });
    section(&mut out, "hooked calls", &all("hooked_calls"), |v| {
        format!("{:#x} {} x{}: {} [{}]", n(v, "target"), s(v, "role"), n(v, "count"), s(v, "effect"), s(v, "grade"))
    });
    let (assumed, latched): (Vec<&Value>, Vec<&Value>) =
        list(doc, "register_reads").iter().partition(|v| flag(v, "assumed"));
    section(&mut out, "register reads the emulator made up or assumed", &assumed, read_line);
    section(&mut out, "register reads of what the run wrote", &latched, read_line);
    section(&mut out, "RAM reads of emulator-made or suspect values", &all("ram_reads"), |v| {
        format!("{:#010x} x{} at {:#x}: {}", n(v, "address"), n(v, "count"), n(v, "pc"), s(v, "why"))
    });
    let writes: Vec<&Value> = list(doc, "register_writes").iter().filter(|v| !flag(v, "consumed")).collect();
    section(&mut out, "register writes nothing consumes", &writes, |v| {
        let last = v.get("last").and_then(Value::as_u64).map_or_else(|| "-".to_owned(), |x| format!("{x:#x}"));
        let back = if flag(v, "read_back") { ", read back later" } else { "" };
        format!(
            "{:#010x}/{} <- {last} x{}{back}; {}; {}",
            n(v, "address"),
            n(v, "size"),
            n(v, "count"),
            s(v, "by"),
            s(v, "row")
        )
    });
    let _ = writeln!(out, "\nrun-wide");
    for line in list(doc, "run") {
        let _ = writeln!(out, "  {}", line.as_str().unwrap_or(""));
    }
    let _ = writeln!(out, "limits");
    for line in list(doc, "limits") {
        let _ = writeln!(out, "  {}", line.as_str().unwrap_or(""));
    }
    out
}
