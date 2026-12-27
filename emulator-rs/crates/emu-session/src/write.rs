//! `write_mem`: writes to emulated RAM only (phase 2). It exists for experiments, which put compiled
//! code or edited menu data over the stock bytes in memory after the loader has run (no flash image is changed, so no
//! checksum or signature is involved). The first successful poke arms the flash guard of the DMA engine: guest code
//! can then copy only the partitions `flash` opens into RAM, the rest reads as zeros. Rules: the same domains as `mem` (`policy::check_write`: DRAM after the remap, its
//! uncached alias, SRAM; never register space, flash, the flash view, key ranges or anything unnamed), 1 to 1,024 bytes per
//! poke and 64 pokes or 4,096 bytes per call, and the "guarded poke": with `expect_old` (or `old` in a poke list)
//! every poke is checked against the bytes there first, and if any differs nothing at all is written (`guard`).

use crate::loaded::Loaded;
use crate::policy::{Scratch, check_write};
use crate::proto::{Args, Failure, Reply, parse_hex};
use serde_json::{Value, json};

/// Most pokes in one call.
pub const MAX_POKES: usize = 64;
/// Most bytes written by one call.
pub const MAX_BYTES: usize = 4096;
/// The largest poke file.
const MAX_FILE: u64 = 1 << 20;

struct Poke {
    address: u32,
    old: Option<Vec<u8>>,
    new: Vec<u8>,
}

fn num(v: Option<&Value>) -> Option<u32> {
    match v? {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()),
        Value::String(s) => s.strip_prefix("0x").map_or_else(|| s.parse().ok(), |h| u32::from_str_radix(h, 16).ok()),
        _ => None,
    }
}

fn hex_of(v: Option<&Value>, what: &str) -> Result<Option<Vec<u8>>, Failure> {
    v.filter(|v| !v.is_null())
        .map(|v| {
            let s = v.as_str().ok_or_else(|| Failure::bad(format!("{what}: expected a hex string")))?;
            parse_hex(s).map_err(|e| Failure::bad(format!("{what}: {e}")))
        })
        .transpose()
}

/// The pokes of a list `[{"addr": A, "old": HEX, "new": HEX}, ...]` (the `pokes.json` format; `address` also works).
fn list(v: &Value) -> Result<Vec<Poke>, Failure> {
    let items = v.as_array().ok_or_else(|| Failure::bad("pokes: an array of {addr, old, new}"))?;
    items
        .iter()
        .enumerate()
        .map(|(i, p)| {
            let at = |m: &str| Failure::bad(format!("pokes[{i}]: {m}"));
            let address = num(p.get("addr").or_else(|| p.get("address"))).ok_or_else(|| at("addr: a 32-bit number"))?;
            let new = hex_of(p.get("new"), "new")?.ok_or_else(|| at("new: required"))?;
            let old = hex_of(p.get("old"), "old")?;
            Ok(Poke { address, old, new })
        })
        .collect()
}

impl Loaded {
    /// `write_mem`: one poke (`address`, `hex`, optional `expect_old`), or `pokes` (an inline list) or `pokes_file` (a JSON file
    /// of the list below the scratch folder). Nothing is written unless every poke is allowed and every guard matches.
    pub fn write_mem(&mut self, a: &Args, scratch: &Scratch) -> Reply {
        self.live()?;
        let pokes = match (a.opt_u32("address")?, a.opt_hex("hex")?, a.opt_value("pokes"), a.opt_str("pokes_file")?) {
            (Some(address), Some(new), None, None) => vec![Poke { address, old: a.opt_hex("expect_old")?, new }],
            (None, None, Some(v), None) => list(v)?,
            (None, None, None, Some(p)) => {
                let path = scratch.resolve(p, false)?;
                let meta = std::fs::metadata(&path).map_err(|e| Failure::new("io", format!("{p}: {e}")))?;
                if meta.len() > MAX_FILE {
                    return Err(Failure::bad("pokes_file: at most 1 MiB"));
                }
                let text = emu_core::dump::read(&path).map_err(|e| Failure::new("io", format!("{p}: {e}")))?;
                list(&serde_json::from_slice(&text).map_err(|e| Failure::bad(format!("{p}: {e}")))?)?
            }
            _ => return Err(Failure::bad("write_mem: exactly one of (address, hex), pokes or pokes_file")),
        };
        if pokes.is_empty() || pokes.len() > MAX_POKES || pokes.iter().map(|p| p.new.len()).sum::<usize>() > MAX_BYTES {
            return Err(Failure::bad(format!("write_mem: 1 to {MAX_POKES} pokes and at most {MAX_BYTES} bytes")));
        }
        for (i, p) in pokes.iter().enumerate() {
            check_write(p.address, p.new.len(), self.m.xip())
                .map_err(|r| Failure::new("refused", format!("poke {i}: {r}")))?;
            if p.old.as_ref().is_some_and(|o| o.len() != p.new.len()) {
                return Err(Failure::bad(format!("poke {i}: old and new differ in length")));
            }
        }
        for (i, p) in pokes.iter().enumerate() {
            let Some(old) = &p.old else { continue };
            let have = self.m.read_memory(p.address, old.len()).map_err(|e| Failure::new("emulator", e.to_string()))?;
            if &have != old {
                let msg = format!(
                    "poke {i} at {:#x}: the bytes there are not the expected ones; nothing was written",
                    p.address
                );
                return Err(Failure::new("guard", msg));
            }
        }
        let mut bytes = 0;
        for p in &pokes {
            if let Err(e) = self.m.write_memory(p.address, &p.new) {
                return Err(self.fault(&e));
            }
            bytes += p.new.len();
        }
        if !self.m.flash_dma_guarded() {
            // From the first poke on, request-supplied code may run: the BDMA engine then reads only the partitions `flash`
            // opens (everything else reads as zeros). A machine nobody wrote to keeps the stock boot behaviour.
            let allowed = self.allowed_flash_ranges();
            self.m.guard_flash_dma(allowed);
        }
        let guarded = pokes.iter().filter(|p| p.old.is_some()).count();
        self.ring.borrow_mut().push("write_mem", json!({"pokes": pokes.len(), "bytes": bytes}));
        Ok(json!({"pokes": pokes.len(), "bytes": bytes, "guarded": guarded}))
    }
}
