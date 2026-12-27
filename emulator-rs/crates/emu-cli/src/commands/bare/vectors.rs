//! The vector file of `emu bare --vectors`: schema `emu.vectors/1`, JSON or TSV (see `docs/bare_runner.md`).

// Register numbers are below 32 by construction (the decoder yields `Reg`, the vector parser checks r1..r31).
#![allow(clippy::indexing_slicing)]

use crate::errors::usage;
use serde_json::Value;

/// The schema name a vector file carries.
pub const SCHEMA: &str = "emu.vectors/1";

/// One input vector.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct Vector {
    /// Label for the report (default: the index).
    pub id: String,
    /// `(register, value)` set at entry, after r1 and r9 (r1..r31).
    pub args: Vec<(u8, u32)>,
    /// Words stored at `sp + 4 * i` before the run (the stack arguments; the first is at `0(sp)`).
    pub stack: Vec<u32>,
    /// Memory written before the run.
    pub memory: Vec<(u32, Vec<u8>)>,
    /// Ranges read back after the run, in addition to the file's.
    pub read: Vec<(u32, usize)>,
    /// Instruction budget of this vector (default: the file's, then `--max-insns`).
    pub max_insns: Option<u64>,
}

/// A parsed file.
#[derive(Debug, Default, PartialEq, Eq)]
pub struct VectorFile {
    /// Budget for every vector without its own.
    pub max_insns: Option<u64>,
    /// Memory written before every vector, before the vector's own memory.
    pub preload: Vec<(u32, Vec<u8>)>,
    /// Ranges read back after every vector.
    pub read: Vec<(u32, usize)>,
    /// The vectors.
    pub vectors: Vec<Vector>,
}

fn num(text: &str) -> anyhow::Result<u32> {
    let t = text.trim();
    let bad = || usage(format!("vectors: `{t}` is not a number (decimal, 0x hex, or negative decimal)"));
    if let Some(h) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
        return u32::from_str_radix(h, 16).map_err(|_| bad());
    }
    if let Some(n) = t.strip_prefix('-') {
        return n.parse::<u32>().map(u32::wrapping_neg).map_err(|_| bad());
    }
    t.parse().map_err(|_| bad())
}

fn val(v: &Value) -> anyhow::Result<u32> {
    match v {
        Value::Number(n) => {
            if let Some(u) = n.as_u64() {
                u32::try_from(u).map_err(|_| usage(format!("vectors: {u} does not fit 32 bits")))
            } else if let Some(i) = n.as_i64() {
                i32::try_from(i)
                    .map(i32::cast_unsigned)
                    .map_err(|_| usage(format!("vectors: {i} does not fit 32 bits")))
            } else {
                Err(usage("vectors: numbers must be integers"))
            }
        }
        Value::String(s) => num(s),
        _ => Err(usage("vectors: expected a number or a number string")),
    }
}

fn unhex(text: &str) -> anyhow::Result<Vec<u8>> {
    let t = text.trim();
    if !t.len().is_multiple_of(2) || !t.is_ascii() {
        return Err(usage(format!("vectors: `{t}` is not an even-length hex string")));
    }
    (0..t.len() / 2)
        .map(|i| u8::from_str_radix(&t[2 * i..2 * i + 2], 16).map_err(|_| usage(format!("vectors: bad hex `{t}`"))))
        .collect()
}

fn reg(name: &str) -> anyhow::Result<u8> {
    name.strip_prefix('r')
        .and_then(|n| n.parse().ok())
        .filter(|n| (1..32).contains(n))
        .ok_or_else(|| usage(format!("vectors: `{name}` is not a register r1..r31")))
}

fn mem_list(v: Option<&Value>) -> anyhow::Result<Vec<(u32, Vec<u8>)>> {
    let Some(v) = v else { return Ok(Vec::new()) };
    let items = v.as_array().ok_or_else(|| usage("vectors: memory must be an array of {addr, hex}"))?;
    items
        .iter()
        .map(|m| {
            let addr = val(m.get("addr").ok_or_else(|| usage("vectors: a memory entry needs addr"))?)?;
            let hex = m.get("hex").and_then(Value::as_str).ok_or_else(|| usage("vectors: a memory entry needs hex"))?;
            Ok((addr, unhex(hex)?))
        })
        .collect()
}

fn range_list(v: Option<&Value>) -> anyhow::Result<Vec<(u32, usize)>> {
    let Some(v) = v else { return Ok(Vec::new()) };
    let items = v.as_array().ok_or_else(|| usage("vectors: read must be an array of {addr, len}"))?;
    items
        .iter()
        .map(|m| {
            let addr = val(m.get("addr").ok_or_else(|| usage("vectors: a read entry needs addr"))?)?;
            let len = val(m.get("len").ok_or_else(|| usage("vectors: a read entry needs len"))?)?;
            Ok((addr, len as usize))
        })
        .collect()
}

fn budget(v: Option<&Value>) -> anyhow::Result<Option<u64>> {
    v.map(|x| val(x).map(u64::from)).transpose()
}

fn from_json(text: &str) -> anyhow::Result<VectorFile> {
    let doc: Value = serde_json::from_str(text).map_err(|e| usage(format!("vectors: not JSON: {e}")))?;
    if doc.get("schema").and_then(Value::as_str) != Some(SCHEMA) {
        return Err(usage(format!("vectors: schema must be {SCHEMA}")));
    }
    let list =
        doc.get("vectors").and_then(Value::as_array).ok_or_else(|| usage("vectors: `vectors` must be an array"))?;
    let mut vectors = Vec::new();
    for (i, v) in list.iter().enumerate() {
        let mut args = Vec::new();
        if let Some(a) = v.get("args") {
            for (k, x) in a.as_object().ok_or_else(|| usage("vectors: args must be an object rN: value"))? {
                args.push((reg(k)?, val(x)?));
            }
        }
        let stack = match v.get("stack") {
            None => Vec::new(),
            Some(s) => s
                .as_array()
                .ok_or_else(|| usage("vectors: stack must be an array of words"))?
                .iter()
                .map(val)
                .collect::<anyhow::Result<_>>()?,
        };
        vectors.push(Vector {
            id: v.get("id").and_then(Value::as_str).map_or_else(|| i.to_string(), str::to_owned),
            args,
            stack,
            memory: mem_list(v.get("memory"))?,
            read: range_list(v.get("read"))?,
            max_insns: budget(v.get("max_insns"))?,
        });
    }
    Ok(VectorFile {
        max_insns: budget(doc.get("max_insns"))?,
        preload: mem_list(doc.get("preload"))?,
        read: range_list(doc.get("read"))?,
        vectors,
    })
}

/// TSV: first line `# emu.vectors/1`, then a header of column names, then one vector per line. Columns: `id`, `rN`
/// (any of r1..r31), `stack` (words joined by `,`), `memory` (`ADDR:HEX` joined by `;`), `read` (`ADDR:LEN` joined by
/// `;`), `max_insns`. An empty cell is unset. Lines starting with `#` after the first are comments.
fn from_tsv(text: &str) -> anyhow::Result<VectorFile> {
    let mut lines = text.lines().filter(|l| !l.trim().is_empty());
    if lines.next().map(|l| l.trim_start_matches('#').trim()) != Some(SCHEMA) {
        return Err(usage(format!("vectors: a TSV file starts with the line `# {SCHEMA}`")));
    }
    let mut rows = lines.filter(|l| !l.starts_with('#'));
    let header: Vec<&str> = rows.next().ok_or_else(|| usage("vectors: no header line"))?.split('\t').collect();
    let mut out = VectorFile::default();
    for (i, line) in rows.enumerate() {
        let cells: Vec<&str> = line.split('\t').collect();
        let mut v = Vector { id: i.to_string(), ..Vector::default() };
        for (name, cell) in header.iter().zip(&cells) {
            let cell = cell.trim();
            if cell.is_empty() {
                continue;
            }
            match *name {
                "id" => cell.clone_into(&mut v.id),
                "stack" => v.stack = cell.split(',').map(num).collect::<anyhow::Result<_>>()?,
                "memory" => {
                    for m in cell.split(';') {
                        let (a, h) = m.split_once(':').ok_or_else(|| usage("vectors: memory cell is ADDR:HEX;..."))?;
                        v.memory.push((num(a)?, unhex(h)?));
                    }
                }
                "read" => {
                    for m in cell.split(';') {
                        let (a, n) = m.split_once(':').ok_or_else(|| usage("vectors: read cell is ADDR:LEN;..."))?;
                        v.read.push((num(a)?, num(n)? as usize));
                    }
                }
                "max_insns" => v.max_insns = Some(u64::from(num(cell)?)),
                r => v.args.push((reg(r)?, num(cell)?)),
            }
        }
        out.vectors.push(v);
    }
    Ok(out)
}

/// Parses a vector file (JSON if it starts with `{`, else TSV).
///
/// # Errors
/// A usage error naming what is wrong.
pub fn parse(text: &str) -> anyhow::Result<VectorFile> {
    if text.trim_start().starts_with('{') { from_json(text) } else { from_tsv(text) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn json_and_tsv_give_the_same_vectors() {
        let j = parse(
            r#"{"schema":"emu.vectors/1","max_insns":500,"vectors":[
                {"id":"a","args":{"r3":7,"r4":"0xffffffff"},"stack":[1,"-1"],"memory":[{"addr":"0x600000","hex":"0102"}],
                 "read":[{"addr":"0x600000","len":2}]}]}"#,
        )
        .unwrap();
        let t = parse(
            "# emu.vectors/1\nid\tr3\tr4\tstack\tmemory\tread\na\t7\t0xffffffff\t1,-1\t0x600000:0102\t0x600000:2\n",
        )
        .unwrap();
        assert_eq!(j.max_insns, Some(500));
        let (a, b) = (&j.vectors[0], &t.vectors[0]);
        assert_eq!(
            (a.stack.clone(), a.memory.clone(), a.read.clone()),
            (b.stack.clone(), b.memory.clone(), b.read.clone())
        );
        assert_eq!(b.stack, vec![1, u32::MAX]);
        assert_eq!(b.args, vec![(3, 7), (4, u32::MAX)]);
    }

    #[test]
    fn bad_input_is_refused() {
        assert!(parse("{\"schema\":\"emu.vectors/2\",\"vectors\":[]}").is_err());
        assert!(parse("# emu.vectors/1\nr0\n1\n").is_err());
        assert!(parse("# emu.vectors/1\nid\tmemory\nx\t0x10:abc\n").is_err());
        assert!(parse("not a vector file").is_err());
    }
}
