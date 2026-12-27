//! What a DDC/CI message did: the settings block, the EEPROM, the register, flash and watched-range record (`load` with
//! `effects`), the OSD picture and the UI record, before and after.

use crate::loaded::Loaded;
use crate::proto::{Failure, hex};
use serde_json::{Map, Value, json};

/// The Dell UP2718Q settings block (`*0x3bfd70`) and the bytes of it that are compared.
pub(crate) const SETTINGS: u32 = 0x004E_DC60;
const SETTINGS_LEN: usize = 0x2000;
/// The most changed runs listed.
const MAX_RUNS: usize = 64;

/// The state of the machine as far as a message can change it.
pub(crate) struct Snapshot {
    settings: Vec<u8>,
    eeprom: Option<Vec<u8>>,
    effects: Option<Value>,
    screen: Option<String>,
    ui: Value,
}

fn emu(e: impl std::fmt::Display) -> Failure {
    Failure::new("emulator", e.to_string())
}

/// Runs of differing bytes as `(offset, old, new)`, each at most 32 bytes.
fn runs(a: &[u8], b: &[u8]) -> Vec<(usize, String, String)> {
    let mut out: Vec<(usize, Vec<u8>, Vec<u8>)> = Vec::new();
    for (at, (&x, &y)) in a.iter().zip(b).enumerate().filter(|(_, (x, y))| x != y) {
        let full = out.len() == MAX_RUNS;
        match out.last_mut() {
            Some((from, old, new)) if *from + old.len() == at && old.len() < 32 => {
                old.push(x);
                new.push(y);
            }
            _ if !full => out.push((at, vec![x], vec![y])),
            _ => break,
        }
    }
    out.into_iter().map(|(at, old, new)| (at, hex(&old), hex(&new))).collect()
}

fn changes(a: &[u8], b: &[u8]) -> Value {
    runs(a, b).into_iter().map(|(at, old, new)| json!([at, old, new])).collect()
}

fn count(v: Option<&Value>) -> u64 {
    v.and_then(Value::as_u64).unwrap_or(0)
}

impl Snapshot {
    fn effect(&self, path: &str) -> Option<&Value> {
        self.effects.as_ref().and_then(|e| e.pointer(path))
    }

    /// What differs in `after`.
    #[must_use]
    pub(crate) fn diff(&self, after: &Self) -> Value {
        let mut registers = Map::new();
        for (k, r) in after.effect("/mmio").and_then(Value::as_object).into_iter().flatten() {
            let n = count(r.get("writes")) - count(self.effect("/mmio").and_then(|m| m.get(k)?.get("writes")));
            if n > 0 {
                registers.insert(k.clone(), json!({"writes": n, "last": r.get("last")}));
            }
        }
        let mut calls = Map::new();
        let old = self.effect("/ranges").and_then(Value::as_array);
        for (i, r) in after.effect("/ranges").and_then(Value::as_array).into_iter().flatten().enumerate() {
            let n = count(r.get("calls")) - count(old.and_then(|o| o.get(i)?.get("calls")));
            if n > 0 {
                calls.insert(format!("{:#08x}", count(r.get("lo"))), json!(n));
            }
        }
        let eeprom_writes: u64 = after
            .effect("/eeprom")
            .and_then(Value::as_object)
            .into_iter()
            .flatten()
            .map(|(k, v)| count(v.get("writes")) - count(self.effect("/eeprom").and_then(|e| e.get(k)?.get("writes"))))
            .sum();
        let ops = |s: &Self| s.effect("/flash/ops").and_then(Value::as_array).map_or(0, Vec::len);
        let eeprom = match (&self.eeprom, &after.eeprom) {
            (Some(a), Some(b)) => changes(a, b),
            _ => Value::Null,
        };
        json!({
            "settings": changes(&self.settings, &after.settings),
            "eeprom": eeprom,
            "eeprom_writes": eeprom_writes,
            "flash_ops": ops(after) - ops(self),
            "registers": registers,
            "range_calls": calls,
            "screen": if self.screen == after.screen { "unchanged" } else { "changed" },
            "ui_before": self.ui,
            "ui_after": after.ui,
        })
    }
}

impl Loaded {
    /// The state a message can change, now.
    pub(crate) fn observe(&mut self) -> Result<Snapshot, Failure> {
        let rec = self.record()?;
        let screen = if self.capture.is_some() { Some(self.digest_now()?) } else { None };
        Ok(Snapshot {
            settings: self.m.read_memory(SETTINGS, SETTINGS_LEN).map_err(emu)?,
            eeprom: self.m.eeprom_data(),
            effects: self.m.effects_json(),
            screen,
            ui: json!([rec.ui, rec.page, rec.focus, rec.menu]),
        })
    }
}
