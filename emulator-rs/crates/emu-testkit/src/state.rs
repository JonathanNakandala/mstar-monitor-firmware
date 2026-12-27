//! `state_<image>_<steps>.jsonl`: the reference emulator's `StateFields` at its block boundaries.

use std::collections::BTreeMap;
use std::path::Path;

use emu_core::StateFields;

use crate::json::{JsonLines, Obj, RecordError, hex32, pairs};

/// One record of a state file.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StateRecord {
    /// `start`, `boundary`, `gate:stage2|prefix|app` or `end:<why>`.
    pub tag: String,
    /// 1-based line in the file.
    pub line: usize,
    /// The comparable fields. `latch` holds every key, the XC sub-bank bits (32 and up) included;
    /// `dram_sha256` is all zero when [`Self::dram_known`] is false.
    pub fields: StateFields,
    /// Whether the exporter hashed DRAM for this record (always at start, gates and end; otherwise rarely).
    pub dram_known: bool,
    /// Latch bytes whose key does not fit 32 bits: the XC sub-bank in bits 32...
    /// Informational subset of `fields.latch` (`StateFields.latch` is `u64`-keyed since the main session widened it).
    pub wide_latch: Vec<(u64, u8)>,
    /// Python's `cpu.next_event`: the icount at which the next tick is delivered, at a later block boundary.
    pub next_event: u64,
    /// Whether flash is still mapped at 0 (execute in place).
    pub xip: bool,
    /// The bus phase (`stage1`, `stage2`, `prefix`, `app`).
    pub phase: String,
}

/// Streams the records of a state file, keeping the running latch (records carry a delta unless they are full).
pub struct StateReader {
    lines: JsonLines,
    latch: BTreeMap<u64, u8>,
}

impl StateReader {
    /// Opens `path`.
    ///
    /// # Errors
    /// [`RecordError::Io`] if the file cannot be opened.
    pub fn open(path: &Path) -> Result<Self, RecordError> {
        Ok(Self { lines: JsonLines::open(path)?, latch: BTreeMap::new() })
    }

    fn record(&mut self, line: usize, v: &serde_json::Value) -> Result<StateRecord, RecordError> {
        let o = Obj::of(v, line)?;
        if let Some(full) = o.opt("latch") {
            let items = full.as_array().ok_or_else(|| o.err("latch", "an array"))?;
            self.latch.clear();
            self.apply(items, line)?;
        } else {
            self.apply(o.array("latch_delta")?, line)?;
        }
        let (dram, dram_known) = match o.opt_str("dram_sha256") {
            Some(h) => (hex32(h, line, "dram_sha256")?, true),
            None => ([0; 32], false),
        };
        let mut r = [0u32; 32];
        let regs = o.array("r")?;
        if regs.len() != 32 {
            return Err(o.err("r", "32 registers"));
        }
        for (slot, v) in r.iter_mut().zip(regs) {
            *slot = v.as_u64().and_then(|n| u32::try_from(n).ok()).ok_or_else(|| o.err("r", "32-bit values"))?;
        }
        let mut f = [0u8; 3];
        for (slot, v) in f.iter_mut().zip(o.array("f")?) {
            *slot = v.as_u64().and_then(|n| u8::try_from(n).ok()).ok_or_else(|| o.err("f", "bytes"))?;
        }
        let sprs = pairs(o.array("sprs")?, line, "sprs")?
            .into_iter()
            .map(|(k, v)| Ok((u16::try_from(k).map_err(|_| o.err("sprs", "16-bit numbers"))?, v as u32)))
            .collect::<Result<Vec<_>, RecordError>>()?;
        let fields = StateFields {
            dram_sha256: dram,
            sram_sha256: hex32(o.str("sram_sha256")?, line, "sram_sha256")?,
            r,
            f,
            pc: o.u32("pc")?,
            icount: o.u64("icount")?,
            sprs,
            interrupts: o.u64("interrupts")?,
            skipped_delays: o.u64("skipped_delays")?,
            executed_len: o.u64("executed_len")?,
            latch: self.latch.iter().map(|(k, v)| (*k, *v)).collect(),
        };
        Ok(StateRecord {
            tag: o.str("tag")?.to_owned(),
            line,
            fields,
            dram_known,
            wide_latch: self.latch.iter().filter(|(k, _)| u32::try_from(**k).is_err()).map(|(k, v)| (*k, *v)).collect(),
            next_event: o.u64("next_event")?,
            xip: o.value("xip")?.as_bool().ok_or_else(|| o.err("xip", "a bool"))?,
            phase: o.str("phase")?.to_owned(),
        })
    }

    fn apply(&mut self, items: &[serde_json::Value], line: usize) -> Result<(), RecordError> {
        for (k, v) in pairs(items, line, "latch")? {
            self.latch.insert(
                k,
                u8::try_from(v).map_err(|_| RecordError::Field { line, key: "latch".into(), want: "bytes" })?,
            );
        }
        Ok(())
    }
}

impl Iterator for StateReader {
    type Item = Result<StateRecord, RecordError>;

    fn next(&mut self) -> Option<Self::Item> {
        let (line, v) = match self.lines.next()? {
            Ok(x) => x,
            Err(e) => return Some(Err(e)),
        };
        Some(self.record(line, &v))
    }
}

/// Reads a whole state file. Large files (a latch per record) are better streamed with [`StateReader`].
///
/// # Errors
/// Any [`RecordError`] from opening or parsing.
pub fn load_states(path: &Path) -> Result<Vec<StateRecord>, RecordError> {
    StateReader::open(path)?.collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    const Z: &str = "0000000000000000000000000000000000000000000000000000000000000000";

    fn rec(tag: &str, dram: Option<&str>, latch_key: &str, latch: &str, pc: u32, icount: u64) -> String {
        let regs = vec!["0"; 32].join(",");
        let d = dram.map_or("null".to_owned(), |h| format!("\"{h}\""));
        format!(
            r#"{{"tag":"{tag}","dram_sha256":{d},"sram_sha256":"{Z}","r":[{regs}],"f":[0,1,0],"pc":{pc},"icount":{icount},"sprs":[[17,1]],"interrupts":2,"skipped_delays":3,"executed_len":4,"{latch_key}":{latch},"next_event":2000,"xip":true,"phase":"stage1"}}"#
        )
    }

    #[test]
    fn full_then_delta_records_rebuild_the_latch() {
        let dir = std::env::temp_dir().join(format!("emu_testkit_state_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("s.jsonl");
        let mut f = std::fs::File::create(&path).unwrap();
        let wide = (5u64 << 32) | 0xA020_5F00;
        writeln!(f, "{}", rec("start", Some(Z), "latch", &format!("[[2686451456,1],[{wide},9]]"), 256, 0)).unwrap();
        writeln!(f, "{}", rec("boundary", None, "latch_delta", "[[2686451456,7],[2686451457,8]]", 300, 17)).unwrap();
        let all = load_states(&path).unwrap();
        assert_eq!(all.len(), 2);
        assert!(all[0].dram_known && !all[1].dram_known);
        assert_eq!(all[0].fields.latch, [(2_686_451_456, 1), (wide, 9)]);
        assert_eq!(all[0].wide_latch, [(wide, 9)]);
        assert_eq!(all[1].fields.latch, [(2_686_451_456, 7), (2_686_451_457, 8), (wide, 9)]);
        assert_eq!(all[1].wide_latch, [(wide, 9)], "a delta keeps earlier bytes, wide ones included");
        assert_eq!((all[1].fields.pc, all[1].fields.icount, all[1].fields.f), (300, 17, [0, 1, 0]));
        assert_eq!(all[1].next_event, 2000);
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_bad_record_names_its_line() {
        let dir = std::env::temp_dir().join(format!("emu_testkit_state_bad_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("s.jsonl");
        std::fs::write(&path, "{\"tag\":\"x\"}\n").unwrap();
        let e = load_states(&path).unwrap_err().to_string();
        assert!(e.contains("line 1"), "{e}");
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
