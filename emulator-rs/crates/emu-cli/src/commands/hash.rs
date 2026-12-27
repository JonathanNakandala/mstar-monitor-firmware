//! `emu hash --steps N [--json]`: the comparable state fields after a run.

use crate::cli::HashArgs;
use crate::{exec, format, load, record};
use emu_machine::digest;

/// Runs the command.
pub fn run(a: &HashArgs) -> anyhow::Result<u8> {
    let mut m = load::machine(&a.image)?;
    for q in &a.quirks {
        let (name, on) = match q.split_once('=') {
            Some((n, "on")) => (n, true),
            Some((n, "off")) => (n, false),
            _ => return Err(crate::errors::usage(format!("--quirk wants NAME=on|off, got {q:?}"))),
        };
        if !m.cpu.quirks.set(name, on) {
            return Err(crate::errors::usage(format!("{name:?} is not a quirk switch")));
        }
    }
    let tag = if a.boot {
        exec::boot(&mut m)?;
        "boot"
    } else {
        m.step(a.steps.unwrap_or(0)).map_err(|e| exec::stop(&m, e))?;
        "hash"
    };
    if a.json {
        println!("{}", record::of_machine(&m, tag, !a.no_dram));
    } else {
        let fields = m.state_fields_with(!a.no_dram, true);
        println!("{}", format::summary(&m));
        println!("digest {}", record::hex(&digest(&fields)));
    }
    Ok(0)
}
