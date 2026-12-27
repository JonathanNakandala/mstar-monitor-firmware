//! The monitor profiles of `simulators/fald_sim/profiles/*.json` (their `sim` part), built into the program. The Python
//! simulator reads the same files, so every value is written in one place. The JSON files say for every value whether
//! it is from firmware or assumed. No value has a default here: a file that lacks one is refused.

use fald_core::{Curve, Layout, Params, Spatial};
use serde_json::{Map, Value};

use crate::Optics;

/// The embedded files; a test holds this list to the folder.
const FILES: [&str; 2] = [
    include_str!("../../../../simulators/fald_sim/profiles/dell_up2718q.json"),
    include_str!("../../../../simulators/fald_sim/profiles/ktc_gp27u.json"),
];

/// The profile and mode used when none is asked for.
pub const DEFAULT: (&str, &str) = ("dell-up2718q", "normal");

/// A monitor's settings and grid in one picture mode.
#[derive(Clone, Debug)]
pub struct Profile {
    /// The name `--profile` takes.
    pub id: String,
    /// The monitor.
    pub title: String,
    /// Its own zone grid.
    pub layout: Layout,
    /// The settings of the picture mode.
    pub params: Params,
    /// Light spread and LCD, all assumed.
    pub optics: Optics,
    /// What is not from that monitor's firmware.
    pub assumed: String,
}

type Obj = Map<String, Value>;

fn field<'a>(o: &'a Obj, key: &str) -> Result<&'a Value, String> {
    o.get(key).ok_or_else(|| format!("missing {key:?}"))
}

fn object<'a>(o: &'a Obj, key: &str) -> Result<&'a Obj, String> {
    field(o, key)?.as_object().ok_or_else(|| format!("{key}: expected an object"))
}

fn text(o: &Obj, key: &str) -> Result<String, String> {
    field(o, key)?.as_str().map(str::to_owned).ok_or_else(|| format!("{key}: expected a text"))
}

fn whole(o: &Obj, key: &str) -> Result<i64, String> {
    field(o, key)?.as_i64().ok_or_else(|| format!("{key}: expected a whole number"))
}

fn real(o: &Obj, key: &str) -> Result<f64, String> {
    field(o, key)?.as_f64().ok_or_else(|| format!("{key}: expected a number"))
}

fn whole_list<const N: usize>(o: &Obj, key: &str) -> Result<[i64; N], String> {
    let list: Option<Vec<i64>> = field(o, key)?.as_array().and_then(|a| a.iter().map(Value::as_i64).collect());
    list.and_then(|l| l.try_into().ok()).ok_or_else(|| format!("{key}: expected {N} whole numbers"))
}

/// Refuses a name that nothing here reads: it would have no effect.
fn only(o: &Obj, what: &str, known: &[&str]) -> Result<(), String> {
    o.keys().find(|k| !known.contains(&k.as_str())).map_or(Ok(()), |k| Err(format!("{what}: unknown {k:?}")))
}

const PARAMS: [&str; 16] = [
    "blend",
    "input_curve",
    "output_curve",
    "spatial",
    "weights",
    "up",
    "down",
    "low_th",
    "high_th",
    "per_zone",
    "max_speed",
    "strength",
    "min_clamp",
    "global_strength",
    "level16",
    "budget",
];

fn params_of(o: &Obj) -> Result<Params, String> {
    only(o, "params", &PARAMS)?;
    let curve = |key| usize::try_from(whole(o, key)?).map(Curve::Index).map_err(|_| format!("{key}: below 0"));
    Ok(Params {
        blend: whole(o, "blend")?,
        input_curve: curve("input_curve")?,
        output_curve: curve("output_curve")?,
        weights: whole_list(o, "weights")?,
        spatial: match text(o, "spatial")?.as_str() {
            "blur" => Spatial::Blur,
            "rings" => Spatial::Rings,
            "none" => Spatial::None,
            other => return Err(format!("spatial: blur, rings or none, not {other:?}")),
        },
        up: whole(o, "up")?,
        down: whole(o, "down")?,
        low_th: whole(o, "low_th")?,
        high_th: whole(o, "high_th")?,
        per_zone: field(o, "per_zone")?.as_bool().ok_or("per_zone: true or false")?,
        max_speed: whole(o, "max_speed")?,
        strength: whole(o, "strength")?,
        min_clamp: whole(o, "min_clamp")?,
        global_strength: whole(o, "global_strength")?,
        level16: whole(o, "level16")?,
        budget: whole(o, "budget")?,
        flat: false,
    })
}

fn optics_of(o: &Obj) -> Result<Optics, String> {
    only(o, "optics", &["sigma", "tail_weight", "tail_sigma", "contrast", "gamma", "peak"])?;
    Ok(Optics {
        sigma: real(o, "sigma")?,
        tail_weight: real(o, "tail_weight")?,
        tail_sigma: real(o, "tail_sigma")?,
        contrast: real(o, "contrast")?,
        gamma: real(o, "gamma")?,
        peak: real(o, "peak")?,
        ambient: 0.0, // the room's light, not the monitor's
    })
}

/// The values whose source is `assumed`, by the names the file gives them.
fn assumed_in(sources: &Obj) -> Result<String, String> {
    let mut out = Vec::new();
    for (what, entry) in sources {
        match entry.get(0).and_then(Value::as_str) {
            Some("assumed") => out.push(what.as_str()),
            Some("firmware" | "computed") => {}
            _ => return Err(format!("sources: {what:?} is neither firmware, computed nor assumed")),
        }
    }
    Ok(out.join("; "))
}

fn sim_part(json: &str) -> Result<Obj, String> {
    let file: Value = serde_json::from_str(json).map_err(|e| e.to_string())?;
    file.get("sim").and_then(Value::as_object).cloned().ok_or_else(|| "no sim part".to_owned())
}

/// Reads one file's `sim` part in a picture mode: `params`, with the values of the mode over them.
///
/// # Errors
/// A text that names the value which is missing, malformed or unknown, or the modes there are.
pub fn from_json(json: &str, mode: &str) -> Result<Profile, String> {
    let sim = sim_part(json)?;
    let modes = object(&sim, "modes")?;
    let known = || modes.keys().map(String::as_str).collect::<Vec<_>>().join(" or ");
    let over = modes.get(mode).ok_or_else(|| format!("--mode is {}, not {mode}", known()))?;
    let mut values = object(&sim, "params")?.clone();
    values.extend(over.as_object().ok_or_else(|| format!("mode {mode}: expected an object"))?.clone());
    let zones = whole_list::<2>(&sim, "zones")?.map(|n| usize::try_from(n).unwrap_or(0));
    Ok(Profile {
        id: text(&sim, "id")?,
        title: text(&sim, "title")?,
        layout: Layout::new(zones[0], zones[1]).ok_or("zones: no such grid")?,
        params: params_of(&values)?,
        optics: optics_of(object(&sim, "optics")?)?,
        assumed: assumed_in(object(&sim, "sources")?)?,
    })
}

/// Names accepted by `--profile`, the default first.
///
/// # Errors
/// If an embedded file is malformed (a test keeps that from happening).
pub fn names() -> Result<Vec<String>, String> {
    FILES.iter().map(|json| text(&sim_part(json)?, "id")).collect()
}

/// Look a profile up (`_` counts as `-`) in a picture mode.
///
/// # Errors
/// A text for a name or a mode that does not exist.
pub fn profile(name: &str, mode: &str) -> Result<Profile, String> {
    let names = names()?;
    let wanted = name.replace('_', "-");
    match names.iter().zip(FILES).find(|(id, _)| **id == wanted) {
        Some((_, json)) => from_json(json, mode),
        None => Err(format!("unknown profile {name}; known: {}", names.join(", "))),
    }
}

impl Profile {
    /// Move to another grid, keeping the profile's power budget per zone.
    pub fn set_layout(&mut self, layout: Layout) {
        self.params.budget = self.params.budget * layout.zones() as i64 / self.layout.zones() as i64;
        self.layout = layout;
    }
}
