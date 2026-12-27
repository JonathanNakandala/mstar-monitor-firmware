//! The random actions (the shapes of the reference emulator's `gen`, with a wider range of signals). One action is one
//! or two `emu serve` requests. No HDCP or mailbox input: such events are dropped and `protected` is never set.

use crate::rng::Rng;
use serde_json::{Value, json};

/// What the loaded board offers.
#[derive(Clone, Default)]
pub(crate) struct Info {
    pub board: String,
    pub keys: Vec<String>,
    pub events: Vec<String>,
}

const VCP: [u8; 44] = [
    0x02, 0x04, 0x05, 0x06, 0x08, 0x10, 0x12, 0x14, 0x16, 0x18, 0x1A, 0x52, 0x60, 0x62, 0x6C, 0x6E, 0x70, 0x72, 0x86,
    0x87, 0x8D, 0xAA, 0xAC, 0xAE, 0xB6, 0xC6, 0xC8, 0xC9, 0xCA, 0xCC, 0xD6, 0xDC, 0xDF, 0xE0, 0xE1, 0xE2, 0xE4, 0xE5,
    0xE8, 0xE9, 0xF0, 0xF1, 0xF2, 0xFD,
];
const VALUES: [u32; 19] =
    [0, 1, 2, 3, 4, 5, 0x0B, 0x0F, 0x11, 0x32, 0x64, 0x65, 0x7F, 0x80, 0xFF, 0x100, 0x7FFF, 0x8000, 0xFFFF];
const TIMINGS: [&str; 10] =
    ["cta:97", "cta:97", "cta:95", "cta:16", "cta:1", "cta:4", "cta:93", "dmt:0x09", "dmt:0x23", "cta:31"];
const PORTS: [&str; 4] = ["dp1", "dp1", "hdmi1", "hdmi2"];

fn hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    let mut out = String::new();
    for b in bytes {
        let _ = write!(out, "{b:02x}");
    }
    out
}

fn hold_ticks(r: &mut Rng) -> u32 {
    match r.below(8) {
        0..=2 => 300,
        3 => 30,
        4 => 100,
        5 => 1000,
        6 => 3000,
        _ => r.range(1, 6000),
    }
}

fn gap_ticks(r: &mut Rng) -> u32 {
    match r.below(6) {
        0 | 1 => 3000,
        2 => 1000,
        3 => 300,
        4 => 50,
        _ => r.range(1, 8000),
    }
}

fn any_key(r: &mut Rng, info: &Info) -> String {
    let key = r.pick(&info.keys);
    if key.starts_with("power") && r.percent(80) {
        let others: Vec<String> = info.keys.iter().filter(|k| !k.starts_with("power")).cloned().collect();
        return r.pick(&others);
    }
    key
}

pub(crate) fn tap(r: &mut Rng, info: &Info) -> Vec<Value> {
    let key = any_key(r, info);
    let (hold, gap) = (hold_ticks(r), gap_ticks(r));
    vec![json!({"op": "key", "key": key, "action": "tap", "hold": hold, "gap": gap})]
}

fn hold_key(r: &mut Rng, info: &Info) -> Vec<Value> {
    let mut out = Vec::new();
    for _ in 0..=r.below(3) {
        out.push(json!({"op": "key", "key": r.pick(&info.keys), "action": "down"}));
        out.push(json!({"op": "run", "ticks": r.range(1, 5000)}));
    }
    out.push(json!({"op": "key", "action": "up"}));
    out
}

pub(crate) fn ddc_op(payload: &[u8]) -> Value {
    json!({"op": "ddc", "payload": hex(payload), "allow_writes": true})
}

fn tail(r: &mut Rng, n: usize) -> Vec<u8> {
    (0..n).map(|_| r.next() as u8).collect()
}

fn ddc(r: &mut Rng) -> Vec<Value> {
    let kind = r.below(100);
    let vcp = if r.percent(85) { r.pick(&VCP) } else { r.next() as u8 };
    let payload = match kind {
        0..=24 => vec![0x01, vcp],
        25..=69 => {
            let value = if r.percent(80) { r.pick(&VALUES) } else { r.range(0, 0xFFFF) };
            vec![0x03, vcp, (value >> 8) as u8, value as u8]
        }
        70..=75 => {
            let any = r.range(0, 0xFFFF);
            let off = r.pick(&[0, 0, 32, 64, 0x200, 0xFFFF, any]);
            vec![0xF3, (off >> 8) as u8, off as u8]
        }
        76..=81 => vec![r.pick(&[0x07, 0x0C])],
        82..=89 => {
            let mut p = vec![r.pick(&[0x01, 0x03, 0x07, 0x0C, 0xF3, 0xE2, 0xE4])];
            let n = r.below(6);
            p.extend(tail(r, n));
            p
        }
        _ => {
            let any = r.below(32);
            let n = r.pick(&[0, 1, 2, 4, 8, 16, 31, any]);
            tail(r, n + 1)
        }
    };
    vec![ddc_op(&payload)]
}

fn signal(r: &mut Rng) -> Value {
    let mut s = json!({"timing": r.pick(&TIMINGS), "format": "rgb", "depth": r.pick(&[8, 8, 10])});
    if r.percent(30) {
        s["format"] = json!(r.pick(&["ycbcr444", "ycbcr422", "ycbcr420"]));
    }
    if r.percent(20) {
        s["depth"] = json!(r.pick(&[6, 12, 16]));
    }
    if r.percent(20) {
        s["colorimetry"] = json!(r.pick(&["bt601", "bt709", "bt2020", "srgb", "adobe_rgb"]));
    }
    if r.percent(20) {
        s["range"] = json!(r.pick(&["full", "limited"]));
    }
    if r.percent(20) {
        s["hdr"] = json!(r.pick(&["hdr10", "hlg", "dolby_vision_flag"]));
    }
    if r.percent(12) {
        s["vrr"] = json!({"kind": r.pick(&["freesync", "hdmi_vrr_flag", "gsync_compat"]), "min_hz": 24, "max_hz": 144});
    }
    if r.percent(12) {
        s["audio"] = json!({"kind": r.pick(&["lpcm", "nonpcm"]), "channels": r.pick(&[2, 6, 8]), "rate_khz": r.pick(&[32, 48, 192])});
    }
    if r.percent(8) {
        s["scrambling"] = json!(true);
    }
    s
}

/// A source file with one device on one port, and time for the firmware to see it.
pub(crate) fn source(r: &mut Rng, info: &Info) -> Vec<Value> {
    let port = r.pick(&PORTS);
    let verb = r.pick(&["plug", "plug", "plug", "unplug", "unplug", "mode", "mode", "hotplug", "blank"]);
    let link = if port.starts_with("dp") { "dp" } else { "hdmi" };
    let mut dev = json!({"kind": "pc", "link": link});
    if link == "dp" {
        dev["dp"] = json!({"rate": r.pick(&["rbr", "hbr", "hbr2", "hbr2", "hbr2"]), "lanes": r.pick(&[1, 2, 4, 4])});
    }
    let gap = r.pick(&[1, 50, 600, 3000]);
    let mut act = json!({"at": {"ticks": 0}, "do": verb, "port": port});
    if verb == "plug" || verb == "mode" {
        act["signal"] = json!("s");
    }
    if verb == "hotplug" {
        act["gap_ticks"] = json!(gap);
    }
    if verb == "unplug" {
        act["at"]["ticks"] = json!(gap);
    }
    let mut timeline = vec![act];
    if verb != "plug" {
        timeline.insert(0, json!({"at": {"ticks": 0}, "do": "plug", "port": port, "signal": "s"}));
    }
    let doc = json!({"schema": "emu.source/1", "board": info.board, "devices": {"d": dev}, "ports": {port: "d"},
        "signals": {"s": signal(r)}, "timeline": timeline});
    let any = r.range(1, 40000);
    vec![json!({"op": "source", "file": doc}), json!({"op": "run", "ticks": r.pick(&[100, 1000, 5000, 20000, any])})]
}

fn board_event(r: &mut Rng, names: &[String]) -> Vec<Value> {
    vec![json!({"op": "event", "name": r.pick(names)}), json!({"op": "run", "ticks": r.range(1, 8000)})]
}

fn time(r: &mut Rng) -> Vec<Value> {
    let any = r.range(1, 100_000);
    vec![json!({"op": "run", "ticks": r.pick(&[1, 100, 3000, 30000, any])})]
}

/// One random action for the board.
pub(crate) fn action(r: &mut Rng, info: &Info) -> Vec<Value> {
    let p = r.below(100);
    let named = |prefixes: &[&str]| -> Vec<String> {
        info.events.iter().filter(|e| prefixes.iter().any(|p| e.starts_with(p))).cloned().collect()
    };
    if info.board == "dell-up2718q" {
        match p {
            0..=41 => tap(r, info),
            42..=47 => hold_key(r, info),
            48..=69 => ddc(r),
            70..=83 => source(r, info),
            84..=90 => board_event(r, &named(&["cable_", "lane_", "ddc_", "source_"])),
            _ => time(r),
        }
    } else {
        let sources = named(&["source_"]);
        match p {
            0..=69 => tap(r, info),
            70..=75 => hold_key(r, info),
            76..=89 if !sources.is_empty() => board_event(r, &sources),
            _ => time(r),
        }
    }
}

/// What a session of the soak starts with two times in three: a source plugged in.
pub(crate) fn plugged(info: &Info) -> Vec<Value> {
    info.events
        .iter()
        .find(|e| *e == "source_plug_dp1" || *e == "source_present")
        .map(|e| vec![json!({"op": "event", "name": e}), json!({"op": "run", "ticks": 10000})])
        .unwrap_or_default()
}
