//! The `emu.source/1` file: devices, ports, named signals and a timeline.

use crate::action_parse::entry;
use crate::dp::{DpLink, DpRate};
use crate::error::{Result, err};
use crate::json::{boolean, check_name, number_of, object, only_keys, string};
use crate::signal::SignalState;
use crate::timeline::Timeline;
use serde_json::Value;
use std::collections::BTreeMap;

/// Schema name of a source file.
pub const SOURCE_SCHEMA: &str = "emu.source/1";

/// The link a device sends on.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Link {
    /// HDMI.
    Hdmi,
    /// `DisplayPort`.
    Dp,
    /// A `DisplayPort` link carried over type-C (a tag only; no alt-mode firmware code is known).
    UsbcDpAlt,
}

impl Link {
    /// The word used in files.
    #[must_use]
    pub const fn word(self) -> &'static str {
        match self {
            Self::Hdmi => "hdmi",
            Self::Dp => "dp",
            Self::UsbcDpAlt => "usbc_dp_alt",
        }
    }
}

/// A connected device.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Device {
    /// What it is (`pc`, `console`, `laptop`, ...): a name for reports.
    pub kind: String,
    /// Link.
    pub link: Link,
    /// For a `DisplayPort` link: rate and lanes (default HBR2 x4).
    pub dp: DpLink,
    /// The device reads the sink's EDID (S5).
    pub edid_read: bool,
    /// Flag only: the device marks its content protected.
    pub protected: bool,
}

/// A checked source file.
#[derive(Clone, Debug, PartialEq)]
pub struct SourceFile {
    /// Board id the file is for.
    pub board: String,
    /// Devices by name.
    pub devices: BTreeMap<String, Device>,
    /// Port name to device name.
    pub ports: BTreeMap<String, String>,
    /// Signals by name.
    pub signals: BTreeMap<String, SignalState>,
    /// DDC/CI messages that can write are allowed (emulator `DdcHost` only).
    pub allow_writes: bool,
    /// The timeline.
    pub timeline: Timeline,
    /// Things that are legal but probably not meant.
    pub warnings: Vec<String>,
}

/// The class a port name implies: `dp*` and `usbc*` are `DisplayPort`, `hdmi*` HDMI.
fn port_link_ok(port: &str, link: Link) -> bool {
    match link {
        Link::Hdmi => port.starts_with("hdmi"),
        Link::Dp | Link::UsbcDpAlt => port.starts_with("dp") || port.starts_with("usbc"),
    }
}

fn device(v: &Value, path: &str) -> Result<Device> {
    let o = object(v, path)?;
    only_keys(o, path, &["kind", "link", "dp", "hdmi", "edid_read", "protected", "usb"])?;
    let kind = string(o, "kind", path)?;
    check_name(kind, &format!("{path}.kind"))?;
    let link = match string(o, "link", path)? {
        "hdmi" => Link::Hdmi,
        "dp" => Link::Dp,
        "usbc_dp_alt" => Link::UsbcDpAlt,
        other => return Err(err(format!("{path}.link"), format!("{other:?} is not one of: hdmi, dp, usbc_dp_alt"))),
    };
    let mut dp = DpLink { rate: DpRate::Hbr2, lanes: 4 };
    if let Some(d) = o.get("dp") {
        let p = format!("{path}.dp");
        let d = object(d, &p)?;
        only_keys(d, &p, &["version", "rate", "lanes"])?;
        if let Some(r) = d.get("rate") {
            let word = r.as_str().unwrap_or("");
            dp.rate = DpRate::parse(word).ok_or_else(|| err(format!("{p}.rate"), "one of rbr, hbr, hbr2, hbr3"))?;
        }
        if let Some(l) = d.get("lanes") {
            let lanes = number_of(l).and_then(|n| u8::try_from(n).ok()).filter(|n| [1, 2, 4].contains(n));
            dp.lanes = lanes.ok_or_else(|| err(format!("{p}.lanes"), "one of 1, 2, 4"))?;
        }
    }
    if let Some(h) = o.get("hdmi") {
        only_keys(object(h, &format!("{path}.hdmi"))?, &format!("{path}.hdmi"), &["version", "scrambling"])?;
    }
    Ok(Device {
        kind: kind.to_owned(),
        link,
        dp,
        edid_read: boolean(o, "edid_read", path, false)?,
        protected: boolean(o, "protected", path, false)?,
    })
}

impl SourceFile {
    /// Parses and checks a file.
    ///
    /// # Errors
    /// An `Err` names the path of the field: bad JSON, wrong schema, unknown key, a port that names no device or no known
    /// class, a signal or port a timeline entry names that is not defined, a state error in the timeline, a DDC message
    /// that can write without `allow_writes`.
    pub fn parse(text: &str) -> Result<Self> {
        let v: Value = serde_json::from_str(text).map_err(|e| err("$", format!("not JSON: {e}")))?;
        let top = object(&v, "$")?;
        only_keys(top, "$", &["schema", "board", "allow_writes", "devices", "ports", "signals", "timeline"])?;
        if top.get("schema").and_then(Value::as_str) != Some(SOURCE_SCHEMA) {
            return Err(err("$.schema", format!("expected {SOURCE_SCHEMA:?}")));
        }
        let board = string(top, "board", "$")?.to_owned();
        let allow_writes = boolean(top, "allow_writes", "$", false)?;
        let empty = Value::Object(serde_json::Map::new());
        let mut devices = BTreeMap::new();
        for (name, d) in object(top.get("devices").unwrap_or(&empty), "$.devices")? {
            check_name(name, &format!("$.devices.{name}"))?;
            devices.insert(name.clone(), device(d, &format!("$.devices.{name}"))?);
        }
        let mut ports = BTreeMap::new();
        for (port, d) in object(top.get("ports").ok_or_else(|| err("$.ports", "required"))?, "$.ports")? {
            let path = format!("$.ports.{port}");
            check_name(port, &path)?;
            let dev = d.as_str().ok_or_else(|| err(&path, "expected a device name"))?;
            let link = devices.get(dev).ok_or_else(|| err(&path, format!("unknown device {dev:?}")))?.link;
            if !port_link_ok(port, link) {
                return Err(err(
                    &path,
                    format!("a {} device cannot sit on port {port:?} (ports start with dp, usbc or hdmi)", link.word()),
                ));
            }
            ports.insert(port.clone(), dev.to_owned());
        }
        let mut signals = BTreeMap::new();
        let mut warnings = Vec::new();
        for (name, s) in object(top.get("signals").unwrap_or(&empty), "$.signals")? {
            check_name(name, &format!("$.signals.{name}"))?;
            let (state, w) = SignalState::from_value(s, &format!("$.signals.{name}"))?;
            warnings.extend(w);
            signals.insert(name.clone(), state);
        }
        let list = top.get("timeline").map_or(Ok(&[][..]), |t| {
            t.as_array().map(Vec::as_slice).ok_or_else(|| err("$.timeline", "expected an array"))
        })?;
        let mut entries = Vec::new();
        for (i, e) in list.iter().enumerate() {
            let parsed = entry(e, i, allow_writes, &board)?;
            if let Some(p) = parsed.action.port().filter(|p| !ports.contains_key(*p)) {
                return Err(err(format!("$.timeline[{i}].port"), format!("port {p:?} is not in $.ports")));
            }
            entries.push(parsed);
        }
        let timeline = Timeline::new(entries, &signals)?;
        Ok(Self { board, devices, ports, signals, allow_writes, timeline, warnings })
    }

    /// The device on a port.
    #[must_use]
    pub fn device_on(&self, port: &str) -> Option<&Device> {
        self.ports.get(port).and_then(|d| self.devices.get(d))
    }

    /// The displayed `protected` flag of a signal on a port: the signal's or its device's. Shown only, never lowered.
    #[must_use]
    pub fn protected_flag(&self, port: &str, signal: &str) -> bool {
        self.signals.get(signal).is_some_and(|s| s.protected) || self.device_on(port).is_some_and(|d| d.protected)
    }
}
