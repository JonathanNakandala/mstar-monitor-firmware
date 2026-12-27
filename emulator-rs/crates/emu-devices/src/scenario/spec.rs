//! The HDMI/input spec (`hdmi_input_spec.json`) as typed data, parsed at load time with `serde_json`.
//! Nothing of its tables is copied into code: registers, offset functions, ports, packet windows and scenario rows
//! all come from the JSON.

use super::addressing::{handle_byte, is_absolute};
use super::specparts::{CaptureSpec, PortSpec, ScenarioSpec, SetSpec, capture, field_mask, summary_span, timing};
use crate::inputsignal::Tag;
use emu_core::{EmuError, EmuResult};
use serde_json::Value;
use std::collections::BTreeMap;

/// The checked-in spec (a research result, data only).
const EMBEDDED: &str = include_str!("../../../../data/input-model/hdmi_input.json");

/// One register of the spec.
#[derive(Clone, Debug)]
pub struct RegSpec {
    /// Spec id, `block.name`.
    pub id: String,
    /// Block (`hdmi_pkt`, `hdmi_rx`, `dp_sdp` ...).
    pub block: String,
    /// Handle of receiver 0 (an absolute RIU byte for the power-management pins).
    pub handle: u32,
    /// Width in bytes (1 or 2).
    pub bytes: u8,
    /// Offset function name (`none`, `o200`, `h3`, `o100`, `dp100`).
    pub offset_fn: String,
    /// Emulator role of the spec (`latch_w1c`, `latch_event`, `input`, `input_paged` ...).
    pub role: String,
    /// Default value of the emulator note, if numeric.
    pub default: Option<u32>,
    /// Handles the firmware writes (acknowledges), parsed from `written_by`.
    pub write_handles: Vec<u32>,
    /// Mask of a masked acknowledge write, parsed from `written_by` (`mask-write 0x4444`).
    pub write_mask: Option<u32>,
    /// Evidence tag of the register.
    pub tag: Tag,
    /// Spec access column (`R`, `RW`, `W1C` ...): a `W` means the firmware writes it, so only the named field bits are fixed.
    pub access: String,
    /// True for a register with one copy per receiver (`scope` is `per_rx`).
    pub per_rx: bool,
    /// Bits the spec names as fields (0 when it names none).
    pub field_mask: u8,
    /// Bytes the register covers: its width, or the longest packet window or `handle..0xNN` range that starts at it.
    pub span: u32,
}

/// The parsed spec.
#[derive(Clone, Debug)]
pub struct Spec {
    /// `spec_version`.
    pub version: String,
    offsets: BTreeMap<String, Vec<u32>>,
    /// Registers.
    pub registers: Vec<RegSpec>,
    /// Ports.
    pub ports: Vec<PortSpec>,
    /// Packet windows: `(first handle, longest payload)` of `packets[]` entries that have a window.
    pub packet_windows: Vec<(u32, usize)>,
    /// Scenario rows.
    pub scenarios: Vec<ScenarioSpec>,
    /// Capture-engine rows (spec 1.1.0).
    pub capture: CaptureSpec,
    /// `timing_model` numbers by name (spec 1.1.0): frame, unplug, replug and switch ticks, the FreeSync wobble.
    pub timing: BTreeMap<String, u32>,
}

fn bad(why: &str) -> EmuError {
    EmuError::InvalidImage(format!("hdmi input spec: {why}"))
}

/// Parses `0x..` hex (or plain decimal) text.
pub(super) fn parse_num(text: &str) -> Option<u32> {
    let t = text.trim();
    t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
}

fn tag(v: Option<&Value>) -> Tag {
    match v.and_then(Value::as_str) {
        Some("C") => Tag::C,
        Some("I") => Tag::I,
        _ => Tag::U,
    }
}

pub(super) fn text<'a>(v: &'a Value, key: &str) -> &'a str {
    v.get(key).and_then(Value::as_str).unwrap_or("")
}

pub(super) fn items<'a>(v: &'a Value, key: &str) -> &'a [Value] {
    v.get(key).and_then(Value::as_array).map_or(&[], Vec::as_slice)
}

fn register(v: &Value) -> Option<RegSpec> {
    let emu = v.get("emulator");
    let (mut write_handles, mut write_mask) = (Vec::new(), None);
    for w in items(v, "written_by") {
        let note = w.get(1).and_then(Value::as_str).unwrap_or("");
        for token in note.split_whitespace() {
            if let Some(n) = parse_num(token.trim_matches(|c: char| !c.is_ascii_alphanumeric())) {
                if note.contains("mask-write") {
                    write_mask = Some(n);
                } else if note.contains("<-") && n >= 0x1000 {
                    write_handles.push(n);
                }
            }
        }
    }
    Some(RegSpec {
        id: text(v, "id").to_owned(),
        block: text(v, "block").to_owned(),
        handle: parse_num(text(v, "handle"))?,
        bytes: if v.get("width_bits").and_then(Value::as_u64)? >= 16 { 2 } else { 1 },
        offset_fn: text(v, "offset_fn").to_owned(),
        role: emu.map_or("", |e| text(e, "role")).to_owned(),
        default: emu.and_then(|e| e.get("default")).and_then(Value::as_u64).map(|d| d as u32),
        write_handles,
        write_mask,
        tag: tag(v.get("tag")),
        access: text(v, "access").to_owned(),
        per_rx: text(v, "scope") == "per_rx",
        field_mask: field_mask(v),
        span: u32::from(if v.get("width_bits").and_then(Value::as_u64)? >= 16 { 2u8 } else { 1 }).max(summary_span(
            text(v, "handle"),
            text(v, "summary"),
            parse_num(text(v, "handle"))?,
        )),
    })
}

impl Spec {
    /// The checked-in spec.
    ///
    /// # Errors
    /// `InvalidImage` if it does not parse (a test keeps that from happening).
    pub fn embedded() -> EmuResult<Self> {
        Self::from_json(EMBEDDED)
    }

    /// Parses spec JSON.
    ///
    /// # Errors
    /// `InvalidImage` for text that is not the spec.
    pub fn from_json(json: &str) -> EmuResult<Self> {
        let v: Value = serde_json::from_str(json).map_err(|e| bad(&e.to_string()))?;
        let mut offsets = BTreeMap::new();
        let funcs =
            v.pointer("/addressing/offset_functions").and_then(Value::as_object).ok_or_else(|| bad("offsets"))?;
        for (name, f) in funcs {
            let list = items(f, "offsets").iter().filter_map(|o| o.as_str().and_then(parse_num)).collect();
            offsets.insert(name.clone(), list);
        }
        let mut registers: Vec<RegSpec> = items(&v, "registers").iter().filter_map(register).collect();
        let ports = items(&v, "ports")
            .iter()
            .map(|p| PortSpec {
                record_index: p.get("record_index").and_then(Value::as_u64).unwrap_or(0) as u32,
                class: text(p, "class").to_owned(),
                rx_index: p.get("rx_index").and_then(Value::as_u64).unwrap_or(0) as u32,
                capture_base: parse_num(text(p, "capture_base_byte")).unwrap_or(0),
            })
            .collect();
        let packet_windows: Vec<(u32, usize)> = items(&v, "packets")
            .iter()
            .filter_map(|p| {
                let len = p.get("max_len").and_then(Value::as_u64).unwrap_or(0) as usize;
                Some((parse_num(text(p, "window_handle"))?, len))
            })
            .collect();
        let scenarios = items(&v, "scenarios")
            .iter()
            .map(|s| ScenarioSpec {
                id: text(s, "id").to_owned(),
                status: text(s, "status").to_owned(),
                applies_to: text(s, "applies_to").to_owned(),
                sets: items(s, "sets")
                    .iter()
                    .map(|x| SetSpec {
                        reg: text(x, "reg").to_owned(),
                        value: text(x, "value").to_owned(),
                        tag: tag(x.get("tag")),
                    })
                    .collect(),
            })
            .collect();
        for r in &mut registers {
            if r.bytes == 1 {
                let window = packet_windows.iter().filter(|w| w.0 == r.handle).map(|w| w.1 as u32).max().unwrap_or(0);
                r.span = r.span.max(window);
            }
        }
        let version = text(&v, "spec_version").to_owned();
        Ok(Self {
            version,
            offsets,
            registers,
            ports,
            packet_windows,
            scenarios,
            capture: capture(&v),
            timing: timing(&v),
        })
    }

    /// The register with this id.
    #[must_use]
    pub fn register(&self, id: &str) -> Option<&RegSpec> {
        self.registers.iter().find(|r| r.id == id)
    }

    /// The scenario row with this id.
    #[must_use]
    pub fn scenario(&self, id: &str) -> Option<&ScenarioSpec> {
        self.scenarios.iter().find(|s| s.id == id)
    }

    /// The handle offset of receiver `rx` under offset function `name` (0 when the function has no entry).
    #[must_use]
    pub fn offset(&self, name: &str, rx: u32) -> u32 {
        self.offsets.get(name).and_then(|o| o.get(rx as usize).or_else(|| o.first())).copied().unwrap_or(0)
    }

    /// The RIU byte of byte index `idx` of register `reg` on receiver `rx` (`idx` counts handles, so a window of 8-bit
    /// registers has the pair structure of [`handle_byte`]; for a 16-bit register `idx` 1 is the high byte).
    #[must_use]
    pub fn byte_of(&self, reg: &RegSpec, rx: u32, idx: u32) -> u32 {
        if is_absolute(reg.handle) {
            return reg.handle + idx;
        }
        if reg.bytes == 2 {
            return handle_byte(reg.handle + self.offset(&reg.offset_fn, rx)) + idx;
        }
        handle_byte(reg.handle + self.offset(&reg.offset_fn, rx) + idx)
    }

    /// Every RIU byte of register `reg` on receiver `rx`, in register order (a 16-bit register is two bytes, an absolute pin one).
    #[must_use]
    pub fn bytes_of(&self, reg: &RegSpec, rx: u32) -> Vec<u32> {
        if is_absolute(reg.handle) {
            return vec![reg.handle];
        }
        let count = if reg.bytes == 2 { 2 } else { reg.span };
        (0..count).map(|k| self.byte_of(reg, rx, k)).collect()
    }

    /// The receivers a register has a copy for: all four when it is per receiver, else the one.
    #[must_use]
    pub fn receivers(&self, reg: &RegSpec) -> std::ops::Range<u32> {
        if reg.per_rx { 0..4 } else { 0..1 }
    }

    /// Resolves a handle written by the firmware (an acknowledge port) on receiver `rx` under the offset function of `reg`.
    #[must_use]
    pub fn byte_of_handle(&self, reg: &RegSpec, rx: u32, handle: u32) -> u32 {
        handle_byte(handle + self.offset(&reg.offset_fn, rx))
    }

    /// Payload bytes of the packet window that starts at `reg` (the longest packet type that uses it).
    #[must_use]
    pub fn window_len(&self, reg: &RegSpec) -> usize {
        self.packet_windows.iter().filter(|w| w.0 == reg.handle).map(|w| w.1).max().unwrap_or(0)
    }

    /// True if `reg` is the first handle of a received-packet data window.
    #[must_use]
    pub fn is_packet_window(&self, reg: &RegSpec) -> bool {
        reg.block == "hdmi_pkt" && reg.bytes == 1 && self.packet_windows.iter().any(|w| w.0 == reg.handle)
    }
}
