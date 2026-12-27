//! The optional `events` group of a profile (additive to `emu.board/1`): named input and source events a scenario
//! can post, and what each one does to the machine, as data. Every effect carries a `reads` text that cites the firmware
//! code which reads the value (address and function): an effect without it is refused, so nothing is invented.
//!
//! The JSON shape is in `emulator-rs/docs/events.md`.
//!
//! Effect kinds: `signal` (`action` attach or detach, `set` a named row set), `write` (`address`, `value`, `width` 1, 2 or
//! 4 bytes, `order` little or big, optional `lane` byte offset for a width-1 write into a wider register, `mode` once,
//! level or bits), `release` (drops level bytes, or the `mask` bits of one), `key` (`op` set, or, andnot on the PM key byte), `ddc` (a DDC/CI message arrives; see `events_ddc`), `irq` (`number`, `action` raise
//! or lower: a source of the interrupt controller, `irq`). A `null` event is skipped.
//! The group is per board: a profile that `extends` another does not inherit its events (their citations are the base's
//! addresses).

use super::Status;
use super::events_ddc::DdcRx;
use super::events_seq::After;
use super::json::{Obj, Res, array, obj, only, opt_num, opt_text, req, req_num, text};
use serde_json::Value;
use std::collections::BTreeMap;

/// Named row sets a `signal` effect may attach (rows of `emu_devices::inputsignal`).
pub const SIGNAL_SETS: &[&str] = &["displayport_4k60"];

/// How a `write` effect acts.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    /// One store through the bus at the event time (RAM, or a register store).
    Once,
    /// The bytes read back as this value (register overlay) until a `release` effect or the end of the run.
    Level,
    /// As [`Mode::Level`], but only the set bits of the value are added to the level byte (width 1): two events can
    /// each hold a bit of one register.
    Bits,
}

/// Byte order of a multi-byte `write` value.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Order {
    /// Low byte at the lowest address (register-file layout of the signal overlay).
    Little,
    /// High byte at the lowest address (AEON word in RAM).
    Big,
}

/// What a `key` effect does to the key byte the PM read returns.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum KeyOp {
    /// Replace.
    Set,
    /// Set bits (press).
    Or,
    /// Clear bits (release).
    AndNot,
}

/// One effect of an event.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Effect {
    /// Attach or detach a named input-signal row set.
    Signal {
        /// True to attach, false to detach.
        attach: bool,
        /// The row set (one of [`SIGNAL_SETS`]).
        set: String,
    },
    /// A write of `width` bytes at `address` (the lane offset is already added).
    Write {
        /// First byte address.
        address: u32,
        /// The value.
        value: u32,
        /// Bytes: 1, 2 or 4.
        width: u8,
        /// Byte order of the value.
        order: Order,
        /// One store or a level.
        mode: Mode,
    },
    /// Drop level bytes `address..address + width`.
    Release {
        /// First byte address.
        address: u32,
        /// Bytes.
        width: u8,
        /// Only these bits of the (one) level byte are dropped; `None` drops the whole bytes.
        mask: Option<u8>,
    },
    /// Change the PM key byte.
    Key {
        /// How.
        op: KeyOp,
        /// The bits or the byte.
        value: u32,
    },
    /// A DDC/CI message arrives on the monitor's DDC line.
    Ddc(Box<DdcRx>),
    /// A numbered interrupt source starts or stops asking for service (turns the controller model on).
    Irq {
        /// Hardware number, 0 to 127.
        number: u32,
        /// True to raise, false to lower.
        assert: bool,
    },
    /// A register that returns a list of values, one per read (`write` with `mode` `sequence`).
    Sequence {
        /// First byte address.
        address: u32,
        /// The values, in read order.
        values: Vec<u32>,
        /// Bytes per value: 1, 2 or 4.
        width: u8,
        /// Byte order of one value.
        order: Order,
        /// What follows the last value.
        after: After,
    },
}

/// An effect with the code citation it was written from.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Cited {
    /// The effect.
    pub effect: Effect,
    /// The firmware code that reads it (address and function).
    pub reads: String,
}

/// A named event.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EventDef {
    /// Free text: what it models.
    pub what: String,
    /// Effects, applied in order.
    pub effects: Vec<Cited>,
}

/// The `events` group: the events a board knows, by name.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Events {
    /// Status of the group.
    pub status: Option<Status>,
    /// Event name to definition.
    pub events: BTreeMap<String, EventDef>,
}

fn word<'a>(o: &'a Obj, key: &str, path: &str, allowed: &[&str]) -> Res<&'a str> {
    let s = req(o, key, path)?.as_str().ok_or_else(|| format!("{path}.{key}: expected a string"))?;
    if allowed.contains(&s) { Ok(s) } else { Err(format!("{path}.{key}: {s:?} is not one of {}", allowed.join(", "))) }
}

fn width(o: &Obj, path: &str) -> Res<u8> {
    match req_num(o, "width", path)? {
        w @ (1 | 2 | 4) => Ok(w as u8),
        _ => Err(format!("{path}.width: 1, 2 or 4 bytes")),
    }
}

/// The `mode` of a `write` effect that is not a sequence.
fn write_mode(o: &Obj, path: &str, width: u8) -> Res<Mode> {
    Ok(match word(o, "mode", path, &["once", "level", "bits", "sequence"])? {
        "once" => Mode::Once,
        "bits" if width == 1 => Mode::Bits,
        "bits" => return Err(format!("{path}.mode: \"bits\" needs width 1")),
        _ => Mode::Level,
    })
}

/// Parses a `release` effect.
fn release(o: &Obj, path: &str) -> Res<Effect> {
    only(o, path, &["kind", "address", "width", "mask", "reads"])?;
    let w = width(o, path)?;
    let mask = match opt_num(o, "mask", path)? {
        None => None,
        Some(m) if w == 1 => Some(u8::try_from(m).map_err(|_| format!("{path}.mask: does not fit a byte"))?),
        Some(_) => return Err(format!("{path}.mask: only for width 1")),
    };
    Ok(Effect::Release { address: req_num(o, "address", path)?, width: w, mask })
}

fn effect(o: &Obj, path: &str) -> Res<Cited> {
    let reads = text(o, "reads", path)?;
    if reads.trim().is_empty() {
        return Err(format!("{path}.reads: cite the firmware code that reads this (address and function)"));
    }
    let kind = word(o, "kind", path, &["signal", "write", "release", "key", "ddc", "irq"])?;
    let effect = match kind {
        "signal" => {
            only(o, path, &["kind", "action", "set", "reads"])?;
            let set = text(o, "set", path)?;
            if !SIGNAL_SETS.contains(&set.as_str()) {
                return Err(format!("{path}.set: {set:?} is not one of {}", SIGNAL_SETS.join(", ")));
            }
            Effect::Signal { attach: word(o, "action", path, &["attach", "detach"])? == "attach", set }
        }
        "write" if o.get("mode").and_then(Value::as_str) == Some("sequence") => super::events_seq::sequence(o, path)?,
        "write" => {
            only(o, path, &["kind", "address", "value", "width", "order", "lane", "mode", "reads"])?;
            let w = width(o, path)?;
            let lane = opt_num(o, "lane", path)?.unwrap_or(0);
            if lane != 0 && w != 1 {
                return Err(format!("{path}.lane: only for a width-1 write"));
            }
            let value = req_num(o, "value", path)?;
            if w < 4 && value >> (8 * u32::from(w)) != 0 {
                return Err(format!("{path}.value: does not fit {w} byte(s)"));
            }
            let order = match opt_text(o, "order", path)?.as_deref() {
                None | Some("little") => Order::Little,
                Some("big") => Order::Big,
                Some(_) => return Err(format!("{path}.order: \"little\" or \"big\"")),
            };
            let mode = write_mode(o, path, w)?;
            let address = req_num(o, "address", path)?.checked_add(lane).ok_or_else(|| format!("{path}.address"))?;
            Effect::Write { address, value, width: w, order, mode }
        }
        "release" => release(o, path)?,
        "ddc" => Effect::Ddc(Box::new(super::events_ddc::ddc_effect(o, path)?)),
        "irq" => {
            only(o, path, &["kind", "number", "action", "reads"])?;
            let number = req_num(o, "number", path)?;
            if number >= crate::IRQ_SOURCES {
                return Err(format!("{path}.number: 0 to 127"));
            }
            Effect::Irq { number, assert: word(o, "action", path, &["raise", "lower"])? == "raise" }
        }
        _ => {
            only(o, path, &["kind", "op", "value", "reads"])?;
            let op = match word(o, "op", path, &["set", "or", "andnot"])? {
                "set" => KeyOp::Set,
                "or" => KeyOp::Or,
                _ => KeyOp::AndNot,
            };
            Effect::Key { op, value: req_num(o, "value", path)? }
        }
    };
    Ok(Cited { effect, reads })
}

pub(super) fn events_of(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<Events> {
    let Some(v) = top.get("events").filter(|v| !v.is_null()) else {
        return Ok(Events::default());
    };
    let o = obj(v, "$.events")?;
    only(o, "$.events", &["status", "events"])?;
    let status = super::json::status(o, "$.events")?;
    statuses.insert("events".to_owned(), status);
    let mut out = Events { status: Some(status), events: BTreeMap::new() };
    let Some(Value::Object(list)) = o.get("events").filter(|v| !v.is_null()) else {
        return Ok(out);
    };
    for (name, def) in list.iter().filter(|(_, d)| !d.is_null()) {
        let path = format!("$.events.events.{name}");
        if name.is_empty() || !name.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_') {
            return Err(format!("{path}: event names are lowercase letters, digits and underscores"));
        }
        let d = obj(def, &path)?;
        only(d, &path, &["what", "effects"])?;
        let mut effects = Vec::new();
        for (i, e) in array(d, "effects", &path)?.iter().enumerate() {
            let p = format!("{path}.effects[{i}]");
            effects.push(effect(obj(e, &p)?, &p)?);
        }
        if effects.is_empty() {
            return Err(format!("{path}.effects: at least one effect"));
        }
        out.events.insert(name.clone(), EventDef { what: text(d, "what", &path)?, effects });
    }
    Ok(out)
}

impl Events {
    /// The known event names, sorted.
    #[must_use]
    pub fn names(&self) -> Vec<&str> {
        self.events.keys().map(String::as_str).collect()
    }
}
