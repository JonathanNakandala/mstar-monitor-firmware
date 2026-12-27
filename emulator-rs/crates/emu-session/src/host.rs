//! The host verbs of a source file as ops (phase 2): `host_read` (an EDID read through the emulator's models) and
//! `edid_change` (the EDID presented on a port changes); the third, `ddc`, is in `ddcop`. The same code as
//! `emu run --source`: `edid::serve` and `ddc_map_of`.

use crate::edid::{model_of, serve};
use crate::loaded::Loaded;
use crate::proto::{Args, Failure, Reply, hex};
use emu_machine::{DdcMap, embedded};
use emu_source::{build_edid, inspect, preset};
use emu_window::side::source_map;
use serde_json::json;
use std::collections::BTreeMap;

/// The preset a port presents until `edid_change` says another.
const DEFAULT_PRESET: &str = "synthetic_uhd60";

/// The EDID each port presents: `(preset name, bytes)`.
#[derive(Default)]
pub struct Presented {
    edids: BTreeMap<String, (String, Vec<u8>)>,
}

/// The DDC map of a built-in board, for code that has an id only ([`DdcMap::for_run`] takes a loaded board).
///
/// # Errors
/// A board with no map that a run can use.
pub fn ddc_map_of(board: &str) -> Result<DdcMap, String> {
    DdcMap::for_run(&embedded(board).map_err(|e| e.to_string())?)
}

fn build(name: &str) -> Result<Vec<u8>, Failure> {
    let spec = preset(name).ok_or_else(|| Failure::bad(format!("unknown EDID preset {name:?}")))?;
    build_edid(&spec).map_err(|e| Failure::bad(e.to_string()))
}

impl Loaded {
    fn port(&self, a: &Args) -> Result<String, Failure> {
        let port = a.str("port")?;
        let map = source_map(self.m.board()).map_err(Failure::bad)?;
        let map = map.ok_or_else(|| Failure::bad(format!("board {} has no source map", self.m.board().id)))?;
        if !map.ports.contains_key(port) {
            let known: Vec<&String> = map.ports.keys().collect();
            return Err(Failure::bad(format!("port {port:?}: the board has {known:?}")));
        }
        Ok(port.to_owned())
    }

    fn presented(&mut self, port: &str) -> Result<&(String, Vec<u8>), Failure> {
        if !self.hosts.edids.contains_key(port) {
            self.hosts.edids.insert(port.to_owned(), (DEFAULT_PRESET.to_owned(), build(DEFAULT_PRESET)?));
        }
        self.hosts.edids.get(port).ok_or_else(|| Failure::new("internal", "no EDID"))
    }

    /// `edid_change`: `port`, `preset` (a synthetic preset of `emu source list`): what the port presents from now on.
    pub fn edid_change(&mut self, a: &Args) -> Reply {
        let (port, name) = (self.port(a)?, a.str("preset")?.to_owned());
        let edid = build(&name)?;
        self.hosts.edids.insert(port.clone(), (name.clone(), edid));
        Ok(json!({"port": port, "preset": name}))
    }

    /// `host_read`: `port`, optional `blocks` (default `[0]`): the EDID blocks as a host reads them through the emulator's
    /// models (the `DisplayPort` SRAM window or the HDMI EEPROM part), with the checksums.
    pub fn host_read(&mut self, a: &Args) -> Reply {
        let port = self.port(a)?;
        let blocks: Vec<u8> = match a.opt_value("blocks") {
            None => vec![0],
            Some(v) => v
                .as_array()
                .and_then(|l| l.iter().map(|b| b.as_u64().and_then(|b| u8::try_from(b).ok())).collect())
                .filter(|l: &Vec<u8>| !l.is_empty() && l.len() <= 4)
                .ok_or_else(|| Failure::bad("blocks: 1 to 4 block numbers"))?,
        };
        let (name, edid) = self.presented(&port)?.clone();
        let bytes = serve(&port, &edid, &blocks).map_err(Failure::bad)?;
        let sums: Vec<bool> = inspect(&bytes).checksums;
        Ok(json!({"port": port, "preset": name, "model": model_of(&port), "blocks": blocks, "bytes": bytes.len(),
            "checksums_ok": sums, "hex": hex(&bytes)}))
    }
}
