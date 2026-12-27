//! Where a firmware keeps its DDC/CI receiver state: the addresses `DdcHost` needs to put a request into the message
//! buffer and read the reply back. The Dell UP2718Q values are the default; other families load a JSON map
//! (`emulator-rs/data/ddc/<board>.json`, found statically.

use crate::board::Board;
use emu_core::{EmuError, EmuResult};
use serde_json::Value;

/// Receiver layout and hook addresses of one firmware.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DdcMap {
    /// Address run to at the top of each pass (the Dell super-loop, or the DDC poll function of a sibling).
    pub main_loop: u32,
    /// Message buffer of port 0.
    pub buffers: u32,
    /// Bytes between two ports' buffers.
    pub buffer_size: u32,
    /// Received-length byte per port.
    pub lengths: u32,
    /// Receiver state byte per port.
    pub states: u32,
    /// The state value meaning "message complete".
    pub complete: u8,
    /// The message parser `(port)`.
    pub parser: u32,
    /// Dell style: called once the reply's length and checksum are in the buffer (the reply is read from there).
    pub checksummed: Option<u32>,
    /// Sibling style: the register-write function `(register, value)`; reply bytes are collected from calls whose
    /// register equals `tx_register`.
    pub tx_write: Option<u32>,
    /// The register `tx_write` is called with for reply bytes (low 16 bits compared).
    pub tx_register: u32,
    /// The register-read routine `(handle) -> byte` behind vendor CC A8, if the family has it.
    pub register_read: Option<u32>,
    /// Per-pass instruction budget.
    pub pass_limit: u64,
    /// Call this routine `(port)` for each pass instead of running to `main_loop`: for firmwares whose application
    /// never gets back to the poll function in the emulator (it still has the receiver state in RAM).
    pub server: Option<u32>,
    /// Boot by executing this many instructions instead of running to `main_loop` (with `server`).
    pub boot_steps: Option<u64>,
}

impl Default for DdcMap {
    fn default() -> Self {
        Self {
            main_loop: crate::consts::MAIN_LOOP,
            buffers: 0x0048_78E2,
            buffer_size: 0x40,
            lengths: 0x0046_A326,
            states: 0x0046_A334,
            complete: 5,
            parser: 0x0027_81D2,
            checksummed: Some(0x0021_0429),
            tx_write: None,
            tx_register: 0,
            register_read: Some(0x0024_2402),
            pass_limit: crate::consts::BOOT_LIMIT,
            server: None,
            boot_steps: None,
        }
    }
}

const KTC: &str = include_str!("../../../data/ddc/ktc-m27p20p.json");
const GP27U: &str = include_str!("../../../data/ddc/cooler-master-gp27u.json");
const LG: &str = include_str!("../../../data/ddc/lg-28mq780.json");
const UP3218K: &str = include_str!("../../../data/ddc/dell-up3218k.json");
const UP3218K_M2T102: &str = include_str!("../../../data/ddc/dell-up3218k-m2t102.json");
const SAMSUNG: &str = include_str!("../../../data/ddc/samsung-odyssey-g5.json");
const SAMSUNG_1012: &str = include_str!("../../../data/ddc/samsung-odyssey-g5-1012.1.json");
const DOUGH: &str = include_str!("../../../data/ddc/dough-spectrum-one.json");

impl DdcMap {
    /// The map of `board`: `ddc.json` of its folder, or the built-in one (the Samsung's depends on the build). `None` if nobody
    /// has found it for this board.
    ///
    /// # Errors
    /// [`EmuError::InvalidArgument`] for a file that cannot be read or parsed.
    pub fn for_board(board: &Board) -> EmuResult<Option<Self>> {
        if board.in_folder() {
            return board.side("ddc.json")?.map(|t| Self::from_json(&t)).transpose();
        }
        let text = match (board.id.as_str(), board.build_id.as_deref()) {
            ("dell-up2718q" | "dell-up2718q-update", _) => return Ok(Some(Self::default())),
            ("ktc-m27p20p", _) => KTC,
            ("cooler-master-gp27u", _) => GP27U,
            ("lg-28mq780", _) => LG,
            ("dell-up3218k", _) => UP3218K,
            ("dell-up3218k-m2t102", _) => UP3218K_M2T102,
            ("samsung-odyssey-g5", Some("1012.1")) => SAMSUNG_1012,
            ("samsung-odyssey-g5", _) => SAMSUNG,
            ("dough-spectrum-one", Some(build)) => return Self::of_build(DOUGH, build),
            _ => return Ok(None),
        };
        Self::from_json(text).map(Some)
    }

    /// The map of one build from a file that holds several: `common` plus the entry of `builds`. `None` for another build.
    fn of_build(text: &str, build: &str) -> EmuResult<Option<Self>> {
        let v: Value = serde_json::from_str(text).map_err(|e| EmuError::InvalidArgument(format!("ddc map: {e}")))?;
        let Some(own) = v.pointer("/builds").and_then(|b| b.get(build)).and_then(Value::as_object) else {
            return Ok(None);
        };
        let mut all = v.get("common").and_then(Value::as_object).cloned().unwrap_or_default();
        all.extend(own.clone());
        Self::from_json(&Value::Object(all).to_string()).map(Some)
    }

    /// [`DdcMap::for_board`] for a machine that is run on: a map that needs its own boot (`server`) does not fit there.
    ///
    /// # Errors
    /// A text that says what the board lacks.
    pub fn for_run(board: &Board) -> Result<Self, String> {
        match Self::for_board(board).map_err(|e| e.to_string())? {
            Some(map) if map.server.is_none() => Ok(map),
            Some(_) => Err(format!("board {}: its DDC map works with `emu ddc` only, not during a run", board.id)),
            None => Err(board.not_yet("DDC map", "ddc.json")),
        }
    }

    /// Reads a map from JSON: an object with the field names above (numbers or `"0x..."` strings); fields that are
    /// missing keep the Dell value except `checksummed` and `register_read`, which are absent unless given.
    ///
    /// # Errors
    /// [`EmuError::InvalidArgument`] for malformed JSON, an unknown key or a value that is not a number.
    pub fn from_json(text: &str) -> EmuResult<Self> {
        let bad = |m: String| EmuError::InvalidArgument(format!("ddc map: {m}"));
        let v: Value = serde_json::from_str(text).map_err(|e| bad(e.to_string()))?;
        let o = v.as_object().ok_or_else(|| bad("not an object".into()))?;
        let mut map = Self { checksummed: None, register_read: None, ..Self::default() };
        for (k, v) in o {
            if matches!(k.as_str(), "board" | "note" | "evidence" | "status") {
                continue;
            }
            let n = num(v).ok_or_else(|| bad(format!("{k}: not a number")))?;
            let w = u32::try_from(n).map_err(|_| bad(format!("{k}: out of range")))?;
            match k.as_str() {
                "main_loop" => map.main_loop = w,
                "buffers" => map.buffers = w,
                "buffer_size" => map.buffer_size = w,
                "lengths" => map.lengths = w,
                "states" => map.states = w,
                "complete" => map.complete = u8::try_from(w).map_err(|_| bad("complete".into()))?,
                "parser" => map.parser = w,
                "checksummed" => map.checksummed = Some(w),
                "tx_write" => map.tx_write = Some(w),
                "tx_register" => map.tx_register = w,
                "register_read" => map.register_read = Some(w),
                "pass_limit" => map.pass_limit = n,
                "server" => map.server = Some(w),
                "boot_steps" => map.boot_steps = Some(n),
                other => return Err(bad(format!("unknown key {other}"))),
            }
        }
        Ok(map)
    }
}

fn num(v: &Value) -> Option<u64> {
    match v {
        Value::Number(n) => n.as_u64(),
        Value::String(s) => {
            let t = s.trim().replace('_', "");
            t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u64::from_str_radix(h, 16).ok())
        }
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn json_overrides_and_rejects() {
        let m = DdcMap::from_json(r#"{"main_loop":"0x20c037","buffer_size":128,"tx_write":"0x20d243","note":"x"}"#)
            .unwrap();
        assert_eq!((m.main_loop, m.buffer_size, m.tx_write, m.checksummed), (0x20_C037, 128, Some(0x20_D243), None));
        assert!(DdcMap::from_json(r#"{"bogus":1}"#).is_err());
        assert!(DdcMap::from_json(r#"{"parser":"zz"}"#).is_err());
    }

    #[test]
    fn every_dough_build_has_its_own_map_and_another_build_has_none() {
        let mut board = crate::embedded("dough-spectrum-one").unwrap();
        assert_eq!(DdcMap::for_board(&board).unwrap(), None, "no build chosen");
        let ids: Vec<String> = board.builds.iter().map(|b| b.id.clone()).collect();
        assert_eq!(ids.len(), 13);
        for id in ids {
            board.build_id = Some(id.clone());
            let m = DdcMap::for_board(&board).unwrap().unwrap_or_else(|| panic!("{id}"));
            assert!(m.buffer_size == 0x80 && m.checksummed.is_some_and(|a| a < m.main_loop), "{id}");
        }
        board.build_id = Some("es07d03-999".into());
        assert_eq!(DdcMap::for_board(&board).unwrap(), None);
    }
}
