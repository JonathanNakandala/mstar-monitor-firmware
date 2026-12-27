//! `emu scenario explain <addr>`: the spec entry of a register byte, found by the same address arithmetic the scenario
//! builder uses (`Spec::bytes_of`), so what it names is what a row serves.

use super::text;
use crate::cli_scenario::ExplainArgs;
use crate::errors::usage;
use emu_devices::scenario::Spec;
use emu_devices::scenario::addressing::{RIU_BASE, handle_byte};
use serde_json::{Value, json};

/// Every spec entry that covers the RIU byte `byte` (a handle below `0xA0000000` is converted first).
pub fn entries(spec: &Spec, addr: u32) -> Vec<Value> {
    let byte = if addr < RIU_BASE { handle_byte(addr) } else { addr };
    let doc = text::document();
    let mut out = Vec::new();
    for reg in &spec.registers {
        for rx in 0..4 {
            let bytes = spec.bytes_of(reg, rx);
            let Some(index) = bytes.iter().position(|b| *b == byte) else { continue };
            if rx > 0 && !reg.per_rx {
                continue;
            }
            let json = doc.as_ref().and_then(|d| text::register(d, &reg.id));
            let field = |k: &str| json.and_then(|j| j.get(k)).cloned().unwrap_or(Value::Null);
            out.push(json!({
                "kind": "register", "register": reg.id, "rx": rx, "byte_index": index, "handle": reg.handle,
                "block": reg.block, "width_bytes": reg.bytes, "access": reg.access, "role": reg.role,
                "tag": format!("{:?}", reg.tag), "per_rx": reg.per_rx, "summary": field("summary"),
                "fields": field("fields"), "written_by": field("written_by"),
            }));
        }
    }
    capture_entries(spec, doc.as_ref(), byte, &mut out);
    out
}

fn capture_entries(spec: &Spec, doc: Option<&Value>, byte: u32, out: &mut Vec<Value>) {
    let Some(doc) = doc else { return };
    for port in &spec.ports {
        for f in text::capture_fields(doc) {
            let (Some(off), bytes) = (f.get("offset").and_then(text::number), f.get("bytes").and_then(Value::as_u64))
            else {
                continue;
            };
            let first = port.capture_base + off;
            if byte >= first && byte < first + u32::try_from(bytes.unwrap_or(1)).unwrap_or(1) {
                out.push(json!({
                    "kind": "capture_engine", "port_record": port.record_index, "class": port.class,
                    "rx": port.rx_index, "offset": off, "byte_index": byte - first,
                    "name": f.get("name"), "rule": f.get("rule"), "value": f.get("value"),
                    "tag": f.get("tag"), "note": f.get("note"),
                }));
            }
        }
    }
}

/// The spec entries of `addr` as the text `explain` prints (also used for a strict stop in a run report).
pub fn lines(entries: &[Value]) -> Vec<String> {
    let s = |e: &Value, k: &str| e.get(k).map(|v| v.as_str().map_or_else(|| v.to_string(), str::to_owned));
    let mut out = Vec::new();
    for e in entries {
        if e.get("kind").and_then(Value::as_str) == Some("capture_engine") {
            out.push(format!(
                "capture_engine port {} ({} rx {}) +{:#x} {} rule {} [{}]",
                e["port_record"],
                s(e, "class").unwrap_or_default(),
                e["rx"],
                e["offset"].as_u64().unwrap_or(0),
                s(e, "name").unwrap_or_default(),
                s(e, "rule").unwrap_or_default(),
                s(e, "tag").unwrap_or_default()
            ));
            continue;
        }
        out.push(format!(
            "{} rx {} byte {} of {} handle {:#x} block {} access {} role {} [{}]",
            s(e, "register").unwrap_or_default(),
            e["rx"],
            e["byte_index"],
            e["width_bytes"],
            e["handle"].as_u64().unwrap_or(0),
            s(e, "block").unwrap_or_default(),
            s(e, "access").unwrap_or_default(),
            s(e, "role").unwrap_or_default(),
            s(e, "tag").unwrap_or_default()
        ));
        if let Some(t) = e.get("summary").and_then(Value::as_str) {
            out.push(format!("  summary: {t}"));
        }
        for f in e.get("fields").and_then(Value::as_array).into_iter().flatten() {
            out.push(format!(
                "  field {} {}: {}",
                s(f, "bits").unwrap_or_default(),
                s(f, "name").unwrap_or_default(),
                s(f, "meaning").unwrap_or_default()
            ));
        }
        for w in e.get("written_by").and_then(Value::as_array).into_iter().flatten() {
            out.push(format!("  written_by: {}", w.to_string().trim_matches(['[', ']'])));
        }
    }
    out
}

/// Runs the command.
pub fn run(a: &ExplainArgs) -> anyhow::Result<u8> {
    let spec = Spec::embedded().map_err(|e| usage(format!("spec: {e}")))?;
    let found = entries(&spec, a.addr);
    let byte = if a.addr < RIU_BASE { handle_byte(a.addr) } else { a.addr };
    if a.json {
        println!("{}", json!({"spec_version": spec.version, "addr": a.addr, "byte": byte, "matches": found}));
        return Ok(0);
    }
    println!("# spec_version {}", spec.version);
    println!("address {:#010x} byte {byte:#010x}", a.addr);
    if found.is_empty() {
        println!("no entry in the spec");
    }
    for l in lines(&found) {
        println!("{l}");
    }
    Ok(0)
}
