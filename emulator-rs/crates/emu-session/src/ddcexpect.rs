//! The `expect_reply` and `expect` fields of the `ddc` op: checked against the reply and the effects of the message.
//! `emu test` records each check as an expectation of the scenario.

use crate::ddcobs::SETTINGS;
use crate::expect::{as_num, compare};
use crate::loaded::Loaded;
use crate::policy::check_read;
use crate::proto::Failure;
use serde_json::{Map, Value, json};

/// Settings fields an effect may name: offset in the settings block and size (input 0 / window 0 copies).
const FIELDS: [(&str, u32, u32); 8] = [
    ("brightness", 0xC89, 1),
    ("contrast", 0x1F1B, 1),
    ("color_temp", 0xCA1, 1),
    ("color_space", 0xCB9, 1),
    ("preset", 0x1CF4, 1),
    ("factory_flags", 0xC3B, 2),
    ("flags_c3f", 0xC3F, 2),
    ("flags_c41", 0xC41, 2),
];

fn check(name: &str, pass: bool, expected: impl Into<String>, actual: &Value) -> Value {
    json!({"name": name, "pass": pass, "expected": expected.into(), "actual": actual})
}

/// `"none"` (no bytes came back) or hex in which `.` stands for any nibble; spaces are ignored.
///
/// # Errors
/// Text that is neither.
pub(crate) fn reply_check(want: &str, reply_hex: &str) -> Result<Value, Failure> {
    let actual = json!(reply_hex);
    if want == "none" {
        return Ok(check("reply", reply_hex.is_empty(), "no reply", &actual));
    }
    let pattern: String = want.chars().filter(|c| !c.is_whitespace()).collect::<String>().to_ascii_lowercase();
    if pattern.is_empty() || !pattern.chars().all(|c| c == '.' || c.is_ascii_hexdigit()) {
        return Err(Failure::bad(r#"expect_reply: "none" or hex, "." for any nibble"#));
    }
    let pass =
        pattern.len() == reply_hex.len() && pattern.chars().zip(reply_hex.chars()).all(|(p, c)| p == '.' || p == c);
    Ok(check("reply", pass, pattern, &actual))
}

fn written(spec: &Map<String, Value>, key: &str) -> Result<bool, Failure> {
    match spec.get(key).and_then(Value::as_str) {
        Some("written" | "changed") => Ok(true),
        Some("unchanged") => Ok(false),
        _ => Err(Failure::bad(format!(r#"expect {key}: "written" or "unchanged""#))),
    }
}

fn count_of(effects: &Value, key: &str) -> u64 {
    effects.get(key).and_then(Value::as_u64).unwrap_or(0)
}

fn some(effects: &Value, key: &str) -> bool {
    match effects.get(key) {
        Some(Value::Array(a)) => !a.is_empty(),
        Some(Value::Object(o)) => !o.is_empty(),
        _ => false,
    }
}

/// A check on the effects alone (`eeprom`, `flash`, `screen`, `settings_block`, `register`), or `None` for a memory check.
fn on_effects(spec: &Map<String, Value>, effects: &Value, recorded: bool) -> Result<Option<Value>, Failure> {
    let name = |d: &str| spec.get("name").and_then(Value::as_str).unwrap_or(d).to_owned();
    let need_record = |what: &str| {
        if recorded {
            Ok(())
        } else {
            Err(Failure::bad(format!("expect {what}: load with \"effects\": {{\"devices\": true}}")))
        }
    };
    let targets = ["eeprom", "flash", "screen", "settings_block"];
    if let Some(key) = targets.iter().find(|k| spec.contains_key(**k)) {
        let want = written(spec, key)?;
        let got = match *key {
            "eeprom" => some(effects, "eeprom") || count_of(effects, "eeprom_writes") > 0,
            "flash" => {
                need_record("flash")?;
                count_of(effects, "flash_ops") > 0
            }
            "screen" => effects.get("screen").and_then(Value::as_str) == Some("changed"),
            _ => some(effects, "settings"),
        };
        return Ok(Some(check(&name(key), want == got, format!("changed {want}"), &json!(got))));
    }
    let Some(r) = spec.get("register") else { return Ok(None) };
    need_record("register")?;
    let address = number(r).ok_or_else(|| Failure::bad("expect register: an address"))?;
    let key = format!("{address:#010x}");
    let hit = effects
        .get("registers")
        .and_then(Value::as_object)
        .into_iter()
        .flatten()
        .find(|(k, _)| k.split('@').next() == Some(key.as_str()));
    if let Some(w) = spec.get("written") {
        let want = w == &json!(true);
        return Ok(Some(check(&name(&key), want == hit.is_some(), format!("written {want}"), &json!(hit.is_some()))));
    }
    let last = hit.and_then(|(_, v)| v.get("last").cloned()).unwrap_or(Value::Null);
    let (pass, expected) = compare(&last, spec)?;
    Ok(Some(check(&name(&key), pass, expected, &last)))
}

/// A JSON number or `"0x.."` string that fits 32 bits.
fn number(v: &Value) -> Option<u32> {
    as_num(v).and_then(|n| format!("{n:.0}").parse().ok())
}

impl Loaded {
    /// One entry of `expect`. The first key that names a target decides the kind.
    ///
    /// # Errors
    /// A malformed entry.
    pub(crate) fn effect_check(&self, spec: &Value, effects: &Value, recorded: bool) -> Result<Value, Failure> {
        let spec = spec.as_object().ok_or_else(|| Failure::bad("expect: a list of objects"))?;
        if let Some(c) = on_effects(spec, effects, recorded)? {
            return Ok(c);
        }
        let (address, size, label) = if let Some(f) = spec.get("setting") {
            let (offset, size) = match f.as_str().and_then(|n| FIELDS.iter().find(|x| x.0 == n)) {
                Some(x) => (x.1, x.2),
                None => (number(f).ok_or_else(|| Failure::bad(format!("expect setting: unknown {f}")))?, 1),
            };
            (SETTINGS.wrapping_add(offset), size, format!("setting {f}"))
        } else if let Some(a) = spec.get("ram") {
            let a = number(a).ok_or_else(|| Failure::bad("expect ram: an address"))?;
            (a, 1, format!("ram {a:#x}"))
        } else {
            return Err(Failure::bad("expect: give setting, ram, register, eeprom, flash, screen or settings_block"));
        };
        let size = spec.get("size").and_then(number).unwrap_or(size) as usize;
        if !matches!(size, 1 | 2 | 4) {
            return Err(Failure::bad("expect: size is 1, 2 or 4"));
        }
        check_read(address, size, self.m.xip())?;
        let bytes = self.m.read_memory(address, size).map_err(|e| Failure::new("emulator", e.to_string()))?;
        let value = bytes.iter().rev().fold(0u32, |v, x| v << 8 | u32::from(*x));
        let actual = json!(value & spec.get("mask").and_then(number).unwrap_or(u32::MAX));
        let (pass, expected) = compare(&actual, spec)?;
        let label = spec.get("name").and_then(Value::as_str).map_or(label, str::to_owned);
        Ok(check(&label, pass, expected, &actual))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reply_patterns() {
        let pass = |w: &str, r: &str| reply_check(w, r).unwrap()["pass"] == json!(true);
        assert!(pass("none", ""));
        assert!(!pass("none", "80be"));
        assert!(pass("80 be", "80be"));
        assert!(pass("88 02 00 10 .. ..", "880200100000"));
        assert!(!pass("88", "8802"));
        assert!(reply_check("zz", "").is_err());
    }
}
