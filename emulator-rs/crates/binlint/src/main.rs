//! `binlint --stock APP (--patched APP | --module FILE | --slot FILE) --symbols TSV --confidence JSON --policy JSON --irq JSON`
//! `[--index TSV] [--runtime LD] [--desc JSON] [--root ADDR]... [--base ADDR] [--report FILE]`
//!
//! Exit 0: every rule passes. 1: a rule fails. 2: nothing fails but a rule was not checked. 3: nothing could be checked.

use binlint::{Input, Status, Target, check, input_json};
use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;
use std::process::ExitCode;

fn read(path: &str) -> Result<Vec<u8>, String> {
    emu_core::dump::read(path).map_err(|e| format!("{path}: {e}"))
}

fn hex(text: &str) -> Result<u32, String> {
    u32::from_str_radix(text.trim_start_matches("0x"), 16).map_err(|e| format!("{text}: {e}"))
}

fn run() -> Result<Status, String> {
    let mut args: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut it = std::env::args().skip(1);
    while let Some(flag) = it.next() {
        let value = it.next().ok_or_else(|| format!("{flag} needs a value"))?;
        args.entry(flag).or_default().push(value);
    }
    let one = |flag: &str| args.get(flag).and_then(|v| v.first()).map(String::as_str);
    let need = |flag: &str| one(flag).ok_or_else(|| format!("{flag} is needed"));
    let json = |flag: &str| input_json(&PathBuf::from(need(flag)?));
    let target = match (one("--patched"), one("--module"), one("--slot")) {
        (Some(p), None, None) => Target::Patched(read(p)?),
        (None, Some(m), None) => Target::Module(read(m)?),
        (None, None, Some(s)) => Target::Slot(read(s)?),
        _ => return Err("give one of --patched, --module and --slot".into()),
    };
    let mut input = Input {
        stock: read(need("--stock")?)?,
        target,
        base: hex(one("--base").unwrap_or("0x203800"))?,
        functions: BTreeMap::new(),
        bounds: BTreeMap::new(),
        names: BTreeMap::new(),
        allowed: BTreeSet::new(),
        policy: json("--policy")?,
        irq: json("--irq")?,
        desc: if one("--desc").is_some() { json("--desc")? } else { serde_json::Value::Null },
        roots: args.get("--root").into_iter().flatten().map(|r| hex(r)).collect::<Result<_, _>>()?,
    };
    input.add_symbols(&PathBuf::from(need("--symbols")?))?;
    if let Some(index) = one("--index") {
        input.add_index(&PathBuf::from(index))?;
    }
    if let Some(ld) = one("--runtime") {
        input.add_runtime(&PathBuf::from(ld))?;
    }
    input.add_confidence(&PathBuf::from(need("--confidence")?))?;
    let report = check(&input)?;
    let out = serde_json::to_string_pretty(&report.json()).map_err(|e| e.to_string())?;
    if let Some(path) = one("--report") {
        std::fs::write(path, &out).map_err(|e| format!("{path}: {e}"))?;
    }
    println!("{out}");
    Ok(report.verdict())
}

fn main() -> ExitCode {
    match run() {
        Ok(Status::Pass) => ExitCode::SUCCESS,
        Ok(Status::Fail) => ExitCode::from(1),
        Ok(Status::NotChecked) => ExitCode::from(2),
        Err(e) => {
            eprintln!("binlint: {e}");
            ExitCode::from(3)
        }
    }
}
