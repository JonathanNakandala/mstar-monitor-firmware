//! What a run did, and how two runs differ.

use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Default)]
pub(crate) struct Obs {
    /// Named state observations in order: outcomes, UI state, pictures, replies, standby arrivals.
    pub state: Vec<(String, String)>,
    /// Register -> last value written and the set of values.
    pub mmio: BTreeMap<String, (u64, Vec<u64>)>,
    pub eeprom: Value,
    pub flash: Value,
    pub icount: u64,
    pub boot_icount: u64,
}

impl Obs {
    pub(crate) fn note(&mut self, key: &str, value: impl Into<String>) {
        self.state.push((key.to_owned(), value.into()));
    }

    pub(crate) fn effects(&mut self, e: &Value) {
        if let Some(m) = e.get("mmio").and_then(Value::as_object) {
            for (k, v) in m {
                let values = v.get("values").and_then(Value::as_array);
                let values = values.map(|a| a.iter().filter_map(Value::as_u64).collect()).unwrap_or_default();
                self.mmio.insert(k.clone(), (v.get("last").and_then(Value::as_u64).unwrap_or(0), values));
            }
        }
        self.eeprom = e.get("eeprom").cloned().unwrap_or_default();
        self.flash = e.get("flash").cloned().unwrap_or_default();
    }
}

fn eeprom_content(v: &Value) -> BTreeMap<String, String> {
    let block = |(k, v): (&String, &Value)| (k.clone(), v["content"].as_str().unwrap_or("").to_owned());
    v.as_object().map(|o| o.iter().map(block).collect()).unwrap_or_default()
}

/// The comparison of a run with the baseline. `own` are the addresses the case perturbed (their own writes-back are an
/// echo of the perturbation, not an effect).
pub(crate) fn diff(base: &Obs, run: &Obs, own: &BTreeSet<u32>) -> Value {
    // By name: a run that stops early has fewer observations.
    let value = |o: &Obs, name: &str| o.state.iter().find(|x| x.0 == name).map(|x| x.1.clone());
    let mut names: Vec<&str> = base.state.iter().map(|x| x.0.as_str()).collect();
    names.extend(run.state.iter().map(|x| x.0.as_str()).filter(|n| base.state.iter().all(|x| x.0 != *n)));
    let mut state: Vec<Value> = names
        .into_iter()
        .filter_map(|n| {
            let (a, b) = (value(base, n), value(run, n));
            (a != b).then(|| json!([n, a, b]))
        })
        .collect();
    let keys: BTreeSet<&String> = base.mmio.keys().chain(run.mmio.keys()).collect();
    let mut regs = Vec::new();
    let mut echo = 0;
    for k in keys {
        if base.mmio.get(k) == run.mmio.get(k) {
            continue;
        }
        let addr = u32::from_str_radix(k.get(2..10).unwrap_or(""), 16).unwrap_or(0);
        if own.contains(&addr) {
            echo += 1;
        } else {
            regs.push(json!([k, base.mmio.get(k).map(|x| x.0), run.mmio.get(k).map(|x| x.0)]));
        }
    }
    let eeprom = eeprom_content(&base.eeprom) != eeprom_content(&run.eeprom);
    // A run without an EEPROM has no flash model either: nothing to compare.
    let flash = !base.flash.is_null() && !run.flash.is_null() && base.flash != run.flash;
    let count = regs.len();
    regs.truncate(12);
    state.truncate(12);
    let class = if flash {
        "flash"
    } else if state.iter().any(|s| s[0].as_str().is_some_and(|n| n.ends_with("result"))) {
        "outcome"
    } else if eeprom {
        "eeprom"
    } else if !state.is_empty() {
        "state"
    } else if count > 0 {
        "registers"
    } else {
        "none"
    };
    json!({"class": class, "state": state, "regs": count, "reg_sample": regs, "echo": echo, "eeprom": eeprom,
        "flash": flash, "icount_delta": run.icount as i64 - base.icount as i64})
}
