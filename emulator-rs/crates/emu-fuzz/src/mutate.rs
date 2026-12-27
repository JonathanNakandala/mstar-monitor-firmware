//! Changes to requests that once reached new code.

use crate::actions::{self, Info};
use crate::rng::Rng;
use serde_json::{Value, json};

fn unhex(s: &str) -> Vec<u8> {
    (0..s.len() / 2).filter_map(|i| s.get(2 * i..2 * i + 2).and_then(|h| u8::from_str_radix(h, 16).ok())).collect()
}

fn ddc_bytes(r: &mut Rng, mut p: Vec<u8>) -> Vec<u8> {
    for _ in 0..=r.below(3) {
        let i = r.below(p.len());
        match r.below(6) {
            0 => {
                if let Some(b) = p.get_mut(i) {
                    *b ^= 1 << r.below(8);
                }
            }
            1 => {
                if let Some(b) = p.get_mut(i) {
                    *b = r.pick(&[0, 1, 2, 3, 0x10, 0x7F, 0x80, 0xFE, 0xFF]);
                }
            }
            2 => {
                if let Some(b) = p.get_mut(i) {
                    *b = if r.percent(50) { b.wrapping_add(1) } else { b.wrapping_sub(1) };
                }
            }
            3 if p.len() < 31 => p.push(r.next() as u8),
            4 if p.len() > 1 => {
                p.pop();
            }
            _ => {
                if let Some(b) = p.get_mut(i) {
                    *b = r.next() as u8;
                }
            }
        }
    }
    p
}

/// `old` changed, at most `most`: unbounded doubling makes a few inputs eat the whole instruction budget.
fn ticks(r: &mut Rng, old: u64, most: u32) -> u32 {
    let old = old.clamp(1, u64::from(most)) as u32;
    let new = match r.below(5) {
        0 => old / 2,
        1 => old * 2,
        2 => old + r.range(1, 50),
        3 => old.saturating_sub(r.range(1, 50)),
        _ => r.range(1, most),
    };
    new.clamp(1, most)
}

/// A few quick taps, any keys: menus are only reached by several presses in a row, soon after one another.
pub(crate) fn walk(r: &mut Rng, info: &Info) -> Vec<Value> {
    let keys: Vec<String> = info.keys.iter().filter(|k| !k.starts_with("power")).cloned().collect();
    (0..2 + r.below(6))
        .map(|_| json!({"op": "key", "key": r.pick(&keys), "action": "tap", "hold": 300, "gap": 600}))
        .collect()
}

/// One request changed in one way (or a new action when it has nothing to change).
pub(crate) fn mutate(r: &mut Rng, info: &Info, op: &Value) -> Vec<Value> {
    let mut o = op.clone();
    match op["op"].as_str() {
        Some("ddc") => {
            let p = ddc_bytes(r, unhex(op["payload"].as_str().unwrap_or_default()));
            vec![actions::ddc_op(&p)]
        }
        Some("key") if op["action"] == "tap" => {
            match r.below(3) {
                0 => o["key"] = json!(r.pick(&info.keys)),
                1 => o["hold"] = json!(ticks(r, op["hold"].as_u64().unwrap_or(300), 6000)),
                _ => o["gap"] = json!(ticks(r, op["gap"].as_u64().unwrap_or(3000), 8000)),
            }
            // the same key several times walks a menu
            if r.percent(30) { vec![o; 2 + r.below(5)] } else { vec![o] }
        }
        Some("run") => {
            o["ticks"] = json!(ticks(r, op["ticks"].as_u64().unwrap_or(100), 30000));
            vec![o]
        }
        Some("source") => {
            // keep the port and verb, change one thing of the signal
            let fresh = actions::source(r, info);
            let field = r.pick(&["timing", "format", "depth", "hdr", "colorimetry", "range", "vrr", "audio"]);
            let new = fresh.first().map(|f| f["file"]["signals"]["s"][field].clone()).unwrap_or_default();
            if let Some(s) = o["file"]["signals"]["s"].as_object_mut() {
                if new.is_null() {
                    s.remove(field);
                } else {
                    s.insert(field.to_owned(), new);
                }
            }
            vec![o, json!({"op": "run", "ticks": r.range(100, 30000)})]
        }
        _ => actions::action(r, info),
    }
}
