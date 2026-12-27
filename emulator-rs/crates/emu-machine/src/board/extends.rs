//! `extends`: a profile that names a base profile and overrides parts of it (additive field of `emu.board/1`).
//!
//! The merge works on the JSON before validation: objects merge key by key (the child wins; the `notes` and `evidence`
//! of a base and its whole `events`, `pm_peer`, `quirks` and `stack` groups are dropped), every other value, arrays
//! included, is replaced as a whole. `"same_program": true` beside `extends` keeps the events and stacks: the program is
//! the base's own, byte for byte (an update file and a dump of the same version). The result must validate as a complete
//! profile, so a child can never produce something a plain profile could not say. Bases are the embedded profiles; chains are limited in depth.

use super::registry::embedded_text;
use serde_json::Value;

/// Longest chain of `extends` accepted (a loop is an error as well).
const MAX_DEPTH: usize = 4;

/// Replaces `extends` by the merged content of the base chain. Returns the merged profile and the id of the direct
/// base (`None` when the profile extends nothing).
pub(crate) fn resolve(value: Value) -> Result<(Value, Option<String>), String> {
    let mut chain = Vec::new();
    let base = base_id(&value)?;
    let mut merged = resolve_in(value, &mut chain)?;
    if base.is_some() {
        append_devices(&mut merged)?;
    }
    Ok((merged, base))
}

fn base_id(value: &Value) -> Result<Option<String>, String> {
    match value.get("extends") {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(s)) => Ok(Some(s.clone())),
        Some(_) => Err("$.extends: expected the id of an embedded profile".into()),
    }
}

fn resolve_in(mut value: Value, chain: &mut Vec<String>) -> Result<Value, String> {
    let Some(base) = base_id(&value)? else {
        return Ok(value);
    };
    if chain.len() >= MAX_DEPTH || chain.contains(&base) {
        return Err(format!("$.extends: chain too deep or looping ({} -> {base})", chain.join(" -> ")));
    }
    let mut same_program = false;
    if let Some(o) = value.as_object_mut() {
        o.remove("extends");
        same_program = match o.remove("same_program") {
            None => false,
            Some(Value::Bool(b)) => b,
            Some(_) => return Err("$.same_program: expected true or false".into()),
        };
    }
    let text = embedded_text(&base).ok_or_else(|| format!("$.extends: no embedded profile {base:?}"))?;
    let parsed: Value = serde_json::from_str(text).map_err(|e| format!("$.extends: base {base:?}: {e}"))?;
    chain.push(base);
    let mut merged = resolve_in(parsed, chain)?;
    strip_prose(&mut merged);
    // Events cite the code of the board that defines them: an extending profile does not inherit them.
    if let Some(o) = merged.as_object_mut() {
        if !same_program {
            o.remove("events");
        }
        o.remove("pm_peer");
        o.remove("quirks");
        // Stack bounds were found in the base's own program.
        if !same_program {
            o.remove("stack");
        }
        // What a base adds for itself (an approval names one board).
        o.remove("add_devices");
        // The same groups inside the base's per-build overlays.
        for build in o.get_mut("builds").and_then(Value::as_array_mut).into_iter().flatten() {
            if let Some(b) = build.as_object_mut() {
                b.remove("pm_peer");
                b.remove("quirks");
                if !same_program {
                    b.remove("stack");
                }
            }
        }
    }
    merge(&mut merged, value);
    Ok(merged)
}

/// `add_devices` (only beside `extends`, not inherited): entries appended to the inherited `devices`, which `devices`
/// would replace.
fn append_devices(merged: &mut Value) -> Result<(), String> {
    let Some(o) = merged.as_object_mut() else { return Ok(()) };
    let Some(add) = o.remove("add_devices") else { return Ok(()) };
    let Value::Array(add) = add else { return Err("$.add_devices: expected an array".into()) };
    match o.get_mut("devices").and_then(Value::as_array_mut) {
        Some(devices) => devices.extend(add),
        None => return Err("$.add_devices: the base has no devices".into()),
    }
    Ok(())
}

pub(super) fn merge(base: &mut Value, over: Value) {
    match (base, over) {
        (Value::Object(b), Value::Object(o)) => {
            // The deprecated `r2_partition` of a child overrides the base's `boot_blob_partition` (same field).
            let renamed = !o.contains_key("boot_blob_partition");
            for (k, v) in o {
                let k = if renamed && k == "r2_partition" { "boot_blob_partition".to_owned() } else { k };
                match b.get_mut(&k) {
                    Some(slot) => merge(slot, v),
                    None => {
                        b.insert(k, v);
                    }
                }
            }
        }
        (slot, v) => *slot = v,
    }
}

/// `notes` and `evidence` describe the profile they are written in, not the ones that extend it: they are not inherited.
fn strip_prose(v: &mut Value) {
    match v {
        Value::Object(o) => {
            o.remove("notes");
            o.remove("evidence");
            // `hooks.pm_xdata` rows require their own `evidence`: that list passes whole.
            o.iter_mut().filter(|(k, _)| k.as_str() != "pm_xdata").for_each(|(_, v)| strip_prose(v));
        }
        Value::Array(a) => a.iter_mut().for_each(strip_prose),
        _ => {}
    }
}
