//! Vector file parsing and small helpers.
use anyhow::{Context, Result, anyhow};
use serde_json::Value;
use std::collections::BTreeMap;

pub(crate) const STUB: u32 = 0x20_0500;
pub(crate) const CALL_LIMIT: u64 = 300_000;
pub(crate) const MMIO: std::ops::Range<u32> = 0xA000_0000..0xA100_0000;

pub(crate) fn hex(s: &str) -> Result<Vec<u8>> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(&s[2 * i..2 * i + 2], 16).map_err(|e| anyhow!("{e}"))).collect()
}

pub(crate) fn num(v: &Value) -> u32 {
    v.as_u64().unwrap_or(0) as u32
}

pub(crate) fn arr(v: &Value) -> &[Value] {
    v.as_array().map_or(&[], Vec::as_slice)
}

pub(crate) fn err<E: std::fmt::Display>(e: E) -> anyhow::Error {
    anyhow!("{e}")
}

pub(crate) struct Callee {
    pub(crate) nargs: usize,
    pub(crate) ptr: BTreeMap<usize, u32>,
    /// `(pointer argument, length argument)` of a buffer the callee may write, such as `memcpy`'s.
    pub(crate) writes: Option<(usize, usize)>,
}

pub(crate) struct Vector {
    pub(crate) name: String,
    pub(crate) entry: u32,
    pub(crate) ranges: Vec<(u32, u32)>,
    pub(crate) pokes: Vec<(u32, Vec<u8>, Vec<u8>)>,
    pub(crate) args: Vec<u32>,
    pub(crate) mem: Vec<(u32, Vec<u8>)>,
    pub(crate) callees: BTreeMap<u32, Callee>,
    /// Instructions the call may take (`"limit"`, default [`CALL_LIMIT`]).
    pub(crate) limit: u64,
}

pub(crate) fn load(path: &str) -> Result<Vec<Vector>> {
    let v: Value = serde_json::from_slice(&emu_core::dump::read(path).with_context(|| path.to_owned())?)?;
    arr(&v)
        .iter()
        .map(|f| {
            let mut callees = BTreeMap::new();
            if let Some(m) = f["callees"].as_object() {
                for (k, c) in m {
                    let ptr = c["ptr"].as_object().map_or_else(BTreeMap::new, |p| {
                        p.iter().map(|(i, n)| (i.parse().unwrap_or(0), num(n))).collect()
                    });
                    let writes = c["writes"].as_array().map(|w| (num(&w[0]) as usize, num(&w[1]) as usize));
                    let nargs = num(&c["nargs"]) as usize;
                    callees.insert(k.parse()?, Callee { nargs, ptr, writes });
                }
            }
            Ok(Vector {
                name: f["name"].as_str().unwrap_or("?").to_owned(),
                entry: num(&f["entry"]),
                ranges: arr(&f["ranges"]).iter().map(|r| (num(&r[0]), num(&r[1]))).collect(),
                pokes: arr(&f["pokes"])
                    .iter()
                    .map(|p| {
                        Ok((
                            num(&p["addr"]),
                            hex(p["old"].as_str().unwrap_or(""))?,
                            hex(p["hex"].as_str().unwrap_or(""))?,
                        ))
                    })
                    .collect::<Result<_>>()?,
                args: arr(&f["args"]).iter().map(num).collect(),
                mem: arr(&f["mem"])
                    .iter()
                    .map(|m| Ok((num(&m["addr"]), hex(m["hex"].as_str().unwrap_or(""))?)))
                    .collect::<Result<_>>()?,
                callees,
                limit: f["limit"].as_u64().unwrap_or(CALL_LIMIT),
            })
        })
        .collect()
}
