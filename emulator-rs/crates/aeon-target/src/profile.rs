//! The `emu.board/1` profile a board overlay points at: read through, never copied.

use std::fmt::Write as _;
use std::fs;
use std::path::Path;

use serde_json::Value;
use sha2::{Digest, Sha256};

use crate::TargetError;

const MAX_EXTENDS_DEPTH: usize = 8;

/// A resolved profile (`extends` applied the way the emulator board loader does it: objects merge, the rest replaces).
#[derive(Clone, Debug)]
pub(crate) struct Profile {
    pub(crate) json: Value,
    pub(crate) sha256: String,
}

fn merge(base: Value, over: Value) -> Value {
    match (base, over) {
        (Value::Object(mut b), Value::Object(o)) => {
            for (k, v) in o {
                let merged = match b.remove(&k) {
                    Some(old) => merge(old, v),
                    None => v,
                };
                b.insert(k, merged);
            }
            Value::Object(b)
        }
        (_, over) => over,
    }
}

fn read_json(path: &Path) -> Result<(Value, Vec<u8>), TargetError> {
    let bytes = fs::read(path).map_err(|e| TargetError(format!("{}: {e}", path.display())))?;
    let value = serde_json::from_slice(&bytes).map_err(|e| TargetError(format!("{}: {e}", path.display())))?;
    Ok((value, bytes))
}

fn resolve(path: &Path, depth: usize) -> Result<Value, TargetError> {
    if depth > MAX_EXTENDS_DEPTH {
        return Err(TargetError(format!("{}: extends chain too deep", path.display())));
    }
    let (mut json, _) = read_json(path)?;
    let Some(obj) = json.as_object_mut() else {
        return Err(TargetError(format!("{}: not an object", path.display())));
    };
    let Some(Value::String(base)) = obj.remove("extends") else { return Ok(json) };
    if base.contains(['/', '\\']) || base.contains("..") {
        return Err(TargetError(format!("{}: bad extends `{base}`", path.display())));
    }
    let dir = path.parent().unwrap_or_else(|| Path::new("."));
    let mut parent = resolve(&dir.join(format!("{base}.json")), depth + 1)?;
    if let Some(p) = parent.as_object_mut() {
        p.remove("notes");
        p.remove("evidence");
    }
    Ok(merge(parent, json))
}

/// Load a profile; the hash is of the file the overlay names (not its parents).
pub(crate) fn load(path: &Path) -> Result<Profile, TargetError> {
    let (_, bytes) = read_json(path)?;
    let mut sha256 = String::new();
    for byte in Sha256::digest(&bytes) {
        // Writing to a String cannot fail.
        let _ = write!(sha256, "{byte:02x}");
    }
    Ok(Profile { json: resolve(path, 0)?, sha256 })
}

impl Profile {
    /// A value at a dotted path, as an address or size.
    pub(crate) fn addr_at(&self, dotted: &str) -> Option<u64> {
        let mut v = &self.json;
        for part in dotted.split('.') {
            v = v.get(part)?;
        }
        crate::json::addr_value(v)
    }

    pub(crate) fn text(&self, key: &str) -> Option<&str> {
        self.json.get(key)?.as_str()
    }
}
