//! The `dma`, `fixed_reads` and `memory_windows` groups of a profile (split from `parse` to keep files short).

use super::json::{Obj, Res, array, num, obj, only, opt_num, opt_text, req_num};
use super::{Dma, MemoryWindow};
use serde_json::Value;

pub(super) fn dma_of(o: &Obj) -> Res<Dma> {
    let noop_modes = array(o, "noop_modes", "$.dma")?
        .iter()
        .enumerate()
        .map(|(i, v)| num(v, &format!("$.dma.noop_modes[{i}]")))
        .collect::<Res<Vec<u32>>>()?;
    let mut withheld = Vec::new();
    for (i, r) in array(o, "withheld", "$.dma")?.iter().enumerate() {
        let path = format!("$.dma.withheld[{i}]");
        let pair = r.as_array().filter(|a| a.len() == 2).ok_or_else(|| format!("{path}: expected [start, end]"))?;
        let [start, end] = [0, 1].map(|k| pair.get(k).map_or_else(|| Err(String::new()), |v| num(v, &path)));
        let (start, end) = (start?, end?);
        if start >= end {
            return Err(format!("{path}: start must be below end"));
        }
        withheld.push((start, end));
    }
    withheld.sort_unstable();
    if withheld.windows(2).any(|w| w.first().zip(w.get(1)).is_some_and(|(a, b)| a.1 > b.0)) {
        return Err("$.dma.withheld: ranges overlap".into());
    }
    let mut withheld_partitions = Vec::new();
    if let Some(v) = o.get("withheld_partitions").filter(|v| !v.is_null()) {
        let list = v.as_array().ok_or("$.dma.withheld_partitions: expected an array of hex ids")?;
        for (i, id) in list.iter().enumerate() {
            let path = format!("$.dma.withheld_partitions[{i}]");
            let s =
                id.as_str().filter(|s| s.len() == 4).ok_or_else(|| format!("{path}: 4 hex digits, e.g. \"010f\""))?;
            withheld_partitions.push(u16::from_str_radix(s, 16).map_err(|_| format!("{path}: not hexadecimal"))?);
        }
    }
    Ok(Dma {
        noop_modes,
        withheld,
        boot_blob_partition: match opt_text(o, "boot_blob_partition", "$.dma")? {
            Some(s) => s,
            // `r2_partition` is the pre-key, kept as a deprecated alias.
            None => opt_text(o, "r2_partition", "$.dma")?.unwrap_or_default(),
        },
        withheld_partitions,
        destination_mask: opt_num(o, "destination_mask", "$.dma")?,
    })
}

pub(super) fn fixed_of(o: &Obj) -> Res<Vec<(u32, u32)>> {
    let mut out: Vec<(u32, u32)> = Vec::new();
    let add = o.get("add_entries").and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
    let lists = [("entries", array(o, "entries", "$.fixed_reads")?.as_slice()), ("add_entries", add)];
    for (name, list) in lists {
        for (i, e) in list.iter().enumerate() {
            let path = format!("$.fixed_reads.{name}[{i}]");
            let e = obj(e, &path)?;
            only(e, &path, &["addr", "value", "role"])?;
            let addr = req_num(e, "addr", &path)?;
            if out.iter().any(|(a, _)| *a == addr) {
                return Err(format!("{path}.addr: {addr:#x} listed twice"));
            }
            out.push((addr, req_num(e, "value", &path)?));
        }
    }
    Ok(out)
}

/// Optional `memory_windows`: `[{"base", "size", "fill", "role"}]`, scratch RAM the board's application touches.
pub(super) fn windows_of(top: &Obj) -> Res<Vec<MemoryWindow>> {
    let Some(list) = top.get("memory_windows").filter(|v| !v.is_null()) else {
        return Ok(Vec::new());
    };
    let list = list.as_array().ok_or("$.memory_windows: expected an array")?;
    let mut out: Vec<MemoryWindow> = Vec::new();
    for (i, w) in list.iter().enumerate() {
        let path = format!("$.memory_windows[{i}]");
        let w = obj(w, &path)?;
        only(w, &path, &["base", "size", "fill", "role"])?;
        let (base, size) = (req_num(w, "base", &path)?, req_num(w, "size", &path)?);
        let fill = opt_num(w, "fill", &path)?
            .map_or(Ok(0), |f| u8::try_from(f).map_err(|_| format!("{path}.fill: one byte")))?;
        // Not over DRAM (0x0 and its uncached alias 0x8000_0000, 256 MiB each), the register space (0xa000_0000, 16 MiB),
        // the SRAM (0xb000_0000, 64 KiB) or the flash window (0xc000_0000, 16 MiB).
        let end = u64::from(base) + u64::from(size);
        let taken = [
            (0, 0x1000_0000),
            (0x8000_0000, 0x9000_0000),
            (0xa000_0000, 0xa100_0000),
            (0xb000_0000, 0xb001_0000),
            (0xc000_0000, 0xc100_0000),
        ];
        if size == 0 || taken.iter().any(|&(lo, hi)| u64::from(base) < hi && lo < end) || end > 0x1_0000_0000 {
            return Err(format!(
                "{path}: a non-empty window clear of DRAM, the register space, the SRAM and the flash window"
            ));
        }
        if out.iter().any(|o| u64::from(base) < u64::from(o.base) + u64::from(o.size) && u64::from(o.base) < end) {
            return Err(format!("{path}: overlaps another window"));
        }
        out.push(MemoryWindow { base, size, fill });
    }
    Ok(out)
}

/// An optional array of strings.
pub(super) fn strings(o: &Obj, key: &str, path: &str) -> Res<Vec<String>> {
    let Some(v) = o.get(key).filter(|v| !v.is_null()) else {
        return Ok(Vec::new());
    };
    let list = v.as_array().ok_or_else(|| format!("{path}.{key}: expected an array of strings"))?;
    list.iter()
        .enumerate()
        .map(|(i, s)| s.as_str().map(str::to_owned).ok_or_else(|| format!("{path}.{key}[{i}]: expected a string")))
        .collect()
}
