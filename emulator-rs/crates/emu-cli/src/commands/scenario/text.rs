//! Spec text for `explain`: the embedded spec JSON (the same file `emu-devices` parses) read for the prose the typed
//! `Spec` does not keep: summary, fields and `written_by` of a register, the names of capture-engine rows.

use serde_json::Value;

const EMBEDDED: &str = include_str!("../../../../../data/input-model/hdmi_input.json");

/// The parsed spec file.
pub fn document() -> Option<Value> {
    serde_json::from_str(EMBEDDED).ok()
}

/// The register object with this id.
pub fn register<'a>(doc: &'a Value, id: &str) -> Option<&'a Value> {
    doc.get("registers")?.as_array()?.iter().find(|r| r.get("id").and_then(Value::as_str) == Some(id))
}

/// `0x..` or decimal text of the spec as a number.
pub fn number(v: &Value) -> Option<u32> {
    match v {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()),
        Value::String(s) => {
            let t = s.trim();
            t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
        }
        _ => None,
    }
}

/// The `capture_engine.fields` entries.
pub fn capture_fields(doc: &Value) -> Vec<&Value> {
    doc.pointer("/capture_engine/fields").and_then(Value::as_array).map(|a| a.iter().collect()).unwrap_or_default()
}
