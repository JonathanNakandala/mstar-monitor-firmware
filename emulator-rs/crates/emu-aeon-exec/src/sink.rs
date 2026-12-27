//! Coverage sink: with `EMU_EXEC_DIR` set, every newly seen `(tag, address, bytes, length)` of an instruction that block
//! execution reached is appended to `$EMU_EXEC_DIR/exec-<pid>.tsv`. The tag is the board id of the machine. A restored
//! snapshot records nothing (the boot snapshot cache is off while the sink is on). Without the variable this costs one
//! load per block.

use std::collections::HashSet;
use std::ffi::OsString;
use std::fmt::Write as _;
use std::fs::File;
use std::io::Write as _;
use std::sync::{Mutex, OnceLock};

type Seen = HashSet<(String, u32, u32, u8)>;

fn sink() -> Option<&'static Mutex<(Seen, File)>> {
    static SINK: OnceLock<Option<Mutex<(Seen, File)>>> = OnceLock::new();
    SINK.get_or_init(|| {
        let dir = std::env::var_os("EMU_EXEC_DIR")?;
        let file = open("exec", &dir)?;
        Some(Mutex::new((Seen::new(), file)))
    })
    .as_ref()
}

pub(crate) fn note(tag: &str, keys: impl Iterator<Item = (u32, u32, u8)>) {
    let Some(m) = sink() else { return };
    let Ok(mut g) = m.lock() else { return };
    let (seen, file) = &mut *g;
    let mut text = String::new();
    for (addr, raw, len) in keys {
        if seen.insert((tag.to_owned(), addr, raw, len)) {
            let _ = writeln!(text, "{tag}\t{addr:x}\t{raw:x}\t{len}");
        }
    }
    if !text.is_empty() {
        // A lost line only makes coverage look smaller.
        let _ = file.write_all(text.as_bytes());
    }
}

type Faults = HashSet<(String, u32, &'static str)>;

fn open(prefix: &str, dir: &OsString) -> Option<File> {
    let name = format!("{prefix}-{}.tsv", std::process::id());
    File::options().create(true).append(true).open(std::path::Path::new(dir).join(name)).ok()
}

/// Fault audit: with `EMU_FAULT_DIR` set, the first time each `(tag, pc, kind)` does something the vendor simulator
/// would fault on (an unaligned halfword or word access, a divide by zero) a line with the address goes to
/// `$EMU_FAULT_DIR/fault-<pid>.tsv`. It records whether or not the trap switch is on, so one run with the switches off
/// lists every such place, not only the first. Without the variable it costs one load, on these rare paths only.
pub(crate) fn fault(tag: &str, pc: u32, kind: &'static str, addr: u32) {
    static SINK: OnceLock<Option<Mutex<(Faults, File)>>> = OnceLock::new();
    let sink = SINK.get_or_init(|| {
        let file = open("fault", &std::env::var_os("EMU_FAULT_DIR")?)?;
        Some(Mutex::new((Faults::new(), file)))
    });
    let Some(Ok(mut g)) = sink.as_ref().map(Mutex::lock) else { return };
    let (seen, file) = &mut *g;
    if seen.insert((tag.to_owned(), pc, kind)) {
        // One write per line, so that a killed process loses nothing that was seen.
        let _ = file.write_all(format!("{tag}\t{pc:x}\t{kind}\t{addr:x}\n").as_bytes());
    }
}
