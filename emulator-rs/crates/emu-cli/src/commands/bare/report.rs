//! The `emu bare` report: text and the `emu.bare/1` JSON.

use emu_machine::{BareEnd, BareMachine, BareRun};
use serde_json::{Value, json};
use std::fmt::Write;

/// The JSON schema name.
pub const SCHEMA: &str = "emu.bare/1";

/// What was loaded, for the report.
pub struct Loaded {
    /// Image path as given.
    pub path: String,
    /// `raw` or `elf`.
    pub format: &'static str,
    /// `little` or `big`: the byte order of the ELF header fields (None for a raw image).
    pub header_order: Option<&'static str>,
    /// Entry address.
    pub entry: u32,
    /// Initial stack pointer.
    pub sp: u32,
    /// `(addr, len)` of each placed range.
    pub ranges: Vec<(u32, usize)>,
    /// `(register, value)` the caller set.
    pub args: Vec<(u8, u32)>,
}

/// Exit status of the process: 0 park or exit 0, 1 fault, 3 instruction budget, 4 exit code not 0.
pub fn status(end: &BareEnd) -> u8 {
    match end {
        BareEnd::Park | BareEnd::Exit(0) => 0,
        BareEnd::Fault(_) => 1,
        BareEnd::MaxInsns => 3,
        BareEnd::Exit(_) => 4,
    }
}

fn reason(end: &BareEnd) -> &'static str {
    match end {
        BareEnd::Park => "park",
        BareEnd::Exit(_) => "exit",
        BareEnd::MaxInsns => "max-insns",
        BareEnd::Fault(_) => "fault",
    }
}

/// The console bytes as printable text: `\n`, `\r`, `\t`, `\\`, `\"` and `\xNN` for the rest outside 0x20..0x7e.
pub fn escape(bytes: &[u8]) -> String {
    let mut out = String::new();
    for &b in bytes {
        match b {
            b'\n' => out.push_str("\\n"),
            b'\r' => out.push_str("\\r"),
            b'\t' => out.push_str("\\t"),
            b'\\' => out.push_str("\\\\"),
            b'"' => out.push_str("\\\""),
            0x20..=0x7e => out.push(char::from(b)),
            _ => {
                let _ = write!(out, "\\x{b:02x}");
            }
        }
    }
    out
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    })
}

/// A requested memory range and what was read there (`None`: the range is not readable).
pub type Dump = (u32, usize, Option<Vec<u8>>);

/// The report as `emu.bare/1` JSON.
pub fn json(m: &BareMachine, run: &BareRun, l: &Loaded, dumps: &[Dump]) -> Value {
    let regs: serde_json::Map<String, Value> =
        m.machine.cpu.r.iter().enumerate().map(|(i, v)| (format!("r{i}"), json!(v))).collect();
    let console = m.console();
    let detail = if let BareEnd::Fault(e) = &run.end { json!(e.to_string()) } else { Value::Null };
    json!({
        "schema": SCHEMA,
        "board": m.machine.board().id,
        "image": {"path": l.path, "format": l.format, "elf_header_order": l.header_order, "entry": l.entry, "sp": l.sp,
                  "ranges": l.ranges.iter().map(|(a, n)| json!({"addr": a, "len": n})).collect::<Vec<_>>(),
                  "args": l.args.iter().map(|(r, v)| json!({"register": format!("r{r}"), "value": v})).collect::<Vec<_>>()},
        "end": {"reason": reason(&run.end), "detail": detail, "status": status(&run.end)},
        "exit_code": m.exit_code(),
        "instructions": run.instructions,
        "pc": m.machine.cpu.pc,
        "registers": regs,
        "console": {"bytes": console.len(), "text": escape(&console), "hex": hex(&console)},
        "dumps": dumps.iter().map(|(a, n, d)| json!({"addr": a, "len": n, "hex": d.as_deref().map(hex)})).collect::<Vec<_>>(),
    })
}

/// The report as text.
pub fn text(m: &BareMachine, run: &BareRun, l: &Loaded, dumps: &[Dump]) -> String {
    let mut o = String::new();
    let _ = writeln!(
        o,
        "board {}  image {} ({})  entry {:#010x}  sp {:#010x}",
        m.machine.board().id,
        l.path,
        l.format,
        l.entry,
        l.sp
    );
    let end = match &run.end {
        BareEnd::Park => "park (returned to the park address)".to_owned(),
        BareEnd::Exit(c) => format!("exit (code {c})"),
        BareEnd::MaxInsns => "max-insns (instruction budget used up)".to_owned(),
        BareEnd::Fault(e) => format!("fault: {e}"),
    };
    let _ = writeln!(o, "end {end}  {} instructions  pc {:#010x}", run.instructions, m.machine.cpu.pc);
    for row in m.machine.cpu.r.chunks(4).enumerate() {
        let cells: Vec<String> =
            row.1.iter().enumerate().map(|(i, v)| format!("r{:<2} {v:#010x}", row.0 * 4 + i)).collect();
        let _ = writeln!(o, "  {}", cells.join("  "));
    }
    let console = m.console();
    let _ = writeln!(o, "console ({} bytes): \"{}\"", console.len(), escape(&console));
    if let Some(c) = m.exit_code() {
        let _ = writeln!(o, "exit code {c}");
    }
    for (a, n, d) in dumps {
        match d {
            Some(d) => {
                for (i, line) in d.chunks(16).enumerate() {
                    let _ = writeln!(o, "  {:#010x}: {}", *a as usize + i * 16, hex(line));
                }
            }
            None => {
                let _ = writeln!(o, "  {a:#010x}+{n}: not readable");
            }
        }
    }
    o
}
