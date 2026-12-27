//! Parsing one `timeline` entry of an `emu.source/1` file, with the DDC write policy.

use crate::error::{Result, err};
use crate::json::{number_of, object, only_keys, string, uint};
use crate::timeline::{Action, Clock, Entry};
use serde_json::{Map, Value};

/// The most data bytes of a DDC/CI message (the standard's 32).
const MAX_DDC: usize = 32;

fn clock_of(o: &Map<String, Value>, path: &str) -> Result<(Clock, u64)> {
    let at = object(o.get("at").ok_or_else(|| err(format!("{path}.at"), "required"))?, &format!("{path}.at"))?;
    only_keys(at, &format!("{path}.at"), &["ticks", "insns"])?;
    match (at.get("ticks"), at.get("insns")) {
        (Some(t), None) => Ok((Clock::Ticks, num(t, &format!("{path}.at.ticks"))?)),
        (None, Some(i)) => Ok((Clock::Insns, num(i, &format!("{path}.at.insns"))?)),
        _ => Err(err(format!("{path}.at"), "exactly one of \"ticks\" or \"insns\"")),
    }
}

fn num(v: &Value, path: &str) -> Result<u64> {
    v.as_u64().ok_or_else(|| err(path, "expected a non-negative integer"))
}

fn bytes(v: &Value, path: &str, max: usize) -> Result<Vec<u8>> {
    let list = v.as_array().ok_or_else(|| err(path, "expected an array of bytes"))?;
    let mut out = Vec::new();
    for (i, b) in list.iter().enumerate() {
        let n = number_of(b).and_then(|n| u8::try_from(n).ok());
        out.push(n.ok_or_else(|| err(format!("{path}[{i}]"), "a byte (0 to 255, or \"0x..\")"))?);
    }
    if out.is_empty() || out.len() > max {
        return Err(err(path, format!("1 to {max} bytes")));
    }
    Ok(out)
}

/// Parses `v` (entry number `index`). A DDC message that can write is refused unless `allow_writes`.
pub(crate) fn entry(v: &Value, index: usize, allow_writes: bool, board: &str) -> Result<Entry> {
    let path = format!("$.timeline[{index}]");
    let o = object(v, &path)?;
    let (clock, at) = clock_of(o, &path)?;
    let verb = string(o, "do", &path)?;
    let (allowed, port_needed): (&[&str], bool) = match verb {
        "plug" | "mode" => (&["signal"], true),
        "unplug" | "blank" => (&[], true),
        "hotplug" => (&["gap_ticks", "gap_insns"], true),
        "edid_change" => (&["preset", "pulse_ticks", "pulse_insns"], true),
        "host_read" => (&["what", "blocks"], true),
        "ddc" => (&["payload"], true),
        "usb" => (&["host", "state"], false),
        "audio" => (&["audio"], true),
        "vrr_rate" => (&["hz"], true),
        _ => {
            let all = "plug, unplug, mode, blank, hotplug, edid_change, host_read, ddc, usb, audio, vrr_rate";
            return Err(err(format!("{path}.do"), format!("unknown verb {verb:?} (verbs: {all})")));
        }
    };
    let mut keys = vec!["at", "do"];
    keys.extend(port_needed.then_some("port"));
    keys.extend(allowed);
    only_keys(o, &path, &keys)?;
    let port = if port_needed { string(o, "port", &path)?.to_owned() } else { String::new() };
    let action = action(verb, o, &path, clock, port, (allow_writes, board))?;
    Ok(Entry { clock, at, action, index })
}

/// The verb's arguments (`port` is empty for `usb`).
fn action(
    verb: &str,
    o: &Map<String, Value>,
    path: &str,
    clock: Clock,
    port: String,
    policy: (bool, &str),
) -> Result<Action> {
    let text = |k: &str| string(o, k, path).map(str::to_owned);
    Ok(match verb {
        "plug" => Action::Plug { port, signal: text("signal")? },
        "mode" => Action::Mode { port, signal: text("signal")? },
        "unplug" => Action::Unplug { port },
        "blank" => Action::Blank { port },
        "hotplug" => {
            let key = if clock == Clock::Ticks { "gap_ticks" } else { "gap_insns" };
            let gap = uint(o, key, path)?;
            if gap == 0 {
                return Err(err(format!("{path}.{key}"), "must be at least 1"));
            }
            Action::Hotplug { port, gap }
        }
        "edid_change" => {
            let preset = text("preset")?;
            if crate::edid::preset(&preset).is_none() {
                let names = crate::edid::preset_names().join(", ");
                let msg = format!("unknown EDID preset {preset:?} (presets: {names})");
                return Err(err(format!("{path}.preset"), msg));
            }
            let key = if clock == Clock::Ticks { "pulse_ticks" } else { "pulse_insns" };
            let pulse = match o.get(key) {
                None => None,
                Some(_) => Some(uint(o, key, path).and_then(|n| {
                    if n == 0 { Err(err(format!("{path}.{key}"), "must be at least 1")) } else { Ok(n) }
                })?),
            };
            Action::EdidChange { port, preset, pulse }
        }
        "host_read" => host_read(o, path, port)?,
        "ddc" => ddc(o, path, port, policy)?,
        "usb" => usb(o, path)?,
        "audio" => {
            let a = o.get("audio").ok_or_else(|| err(format!("{path}.audio"), "required"))?;
            Action::Audio { port, audio: crate::signal_parse::audio(a, &format!("{path}.audio"))? }
        }
        _ => {
            let hz = o.get("hz").and_then(Value::as_f64).filter(|h| *h > 0.0);
            Action::VrrRate { port, hz: hz.ok_or_else(|| err(format!("{path}.hz"), "expected a positive number"))? }
        }
    })
}

fn host_read(o: &Map<String, Value>, path: &str, port: String) -> Result<Action> {
    let what = string(o, "what", path)?.to_owned();
    if what != "edid" {
        return Err(err(format!("{path}.what"), "only \"edid\" is defined"));
    }
    let blocks = match o.get("blocks") {
        None => vec![0],
        Some(b) => bytes_blocks(b, &format!("{path}.blocks"))?,
    };
    Ok(Action::HostRead { port, what, blocks })
}

/// A DDC/CI message. The write policy lives here: a message the DDC data does not call a read (or a no-op) is refused unless
/// the file sets `allow_writes`, and even then it only ever runs against the emulator's own `DdcHost`.
fn ddc(o: &Map<String, Value>, path: &str, port: String, (allow_writes, board): (bool, &str)) -> Result<Action> {
    let at = format!("{path}.payload");
    let payload = bytes(o.get("payload").ok_or_else(|| err(&at, "required"))?, &at, MAX_DDC)?;
    let class = crate::ddc_class::classify(board, &payload);
    if !allow_writes && !class.is_safe() {
        let opcode = payload.first().copied().unwrap_or(0);
        let why = &class.why;
        let msg = format!(
            "opcode {opcode:#04x} can write on the monitor or is not known to be a read, and is refused: {why} (set \"allow_writes\": true to run it on the emulator's own DdcHost)"
        );
        return Err(err(&at, msg));
    }
    Ok(Action::Ddc { port, payload })
}

fn usb(o: &Map<String, Value>, path: &str) -> Result<Action> {
    let host = match string(o, "host", path)? {
        "A" => 'A',
        "B" => 'B',
        _ => return Err(err(format!("{path}.host"), "\"A\" or \"B\"")),
    };
    let attach = match string(o, "state", path)? {
        "attach" => true,
        "detach" => false,
        _ => return Err(err(format!("{path}.state"), "\"attach\" or \"detach\"")),
    };
    Ok(Action::Usb { host, attach })
}

fn bytes_blocks(v: &Value, path: &str) -> Result<Vec<u8>> {
    let blocks = bytes_zero_ok(v, path)?;
    match blocks.iter().find(|b| **b > 3) {
        Some(b) => Err(err(path, format!("block {b} is out of range (0 to 3)"))),
        None => Ok(blocks),
    }
}

fn bytes_zero_ok(v: &Value, path: &str) -> Result<Vec<u8>> {
    let list = v.as_array().ok_or_else(|| err(path, "expected an array of block numbers"))?;
    if list.is_empty() {
        return Err(err(path, "at least one block"));
    }
    list.iter()
        .enumerate()
        .map(|(i, b)| {
            b.as_u64().and_then(|n| u8::try_from(n).ok()).ok_or_else(|| err(format!("{path}[{i}]"), "a block number"))
        })
        .collect()
}
