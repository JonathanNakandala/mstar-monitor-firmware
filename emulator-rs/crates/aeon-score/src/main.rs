//! `aeon-score`: grade AEON R2 code for a board. Offline and read-only; writes only the record it is asked for.
//!
//! ```text
//! aeon-score --board ID [--root DIR] [--evidence FILE] [--allow-unconfirmed off|T1|T2] [--out FILE] [--quiet]
//!            ( --object FILE.o [--base ADDR]
//!            | --image FILE --base ADDR --regions TSV [--shift N]
//!            | --listing FILE [--base ADDR] [--name NAME] )
//! ```
//! Exit status: 0 scored, 2 usage or input error. A low grade is not an error.
#![forbid(unsafe_code)]
#![allow(clippy::doc_markdown)]

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use aeon_score::input;
use aeon_score::{Ctx, Evidence, Flag, Function, Run, score};

#[derive(Default)]
struct Args(BTreeMap<String, String>);

const VALUE_FLAGS: [&str; 12] = [
    "board",
    "root",
    "evidence",
    "allow-unconfirmed",
    "out",
    "object",
    "image",
    "base",
    "regions",
    "listing",
    "name",
    "shift",
];

fn parse_args(argv: &[String]) -> Result<Args, String> {
    let mut out = Args::default();
    let mut it = argv.iter();
    while let Some(arg) = it.next() {
        let key = arg.strip_prefix("--").ok_or_else(|| format!("unexpected argument `{arg}`"))?;
        if key == "quiet" {
            out.0.insert(key.to_owned(), String::new());
        } else if VALUE_FLAGS.contains(&key) {
            let value = it.next().ok_or_else(|| format!("--{key} needs a value"))?;
            out.0.insert(key.to_owned(), value.clone());
        } else {
            return Err(format!("unknown option `--{key}`"));
        }
    }
    Ok(out)
}

fn repo_root(given: Option<&String>) -> Result<PathBuf, String> {
    if let Some(r) = given {
        return Ok(PathBuf::from(r));
    }
    let cwd = std::env::current_dir().map_err(|e| e.to_string())?;
    cwd.ancestors()
        .find(|d| d.join("compiler/targets").is_dir())
        .map(Path::to_path_buf)
        .ok_or_else(|| "not inside the repository; give --root".to_owned())
}

fn read(path: &str) -> Result<Vec<u8>, String> {
    emu_core::dump::read(path).map_err(|e| format!("{path}: {e}"))
}

fn functions(a: &Args) -> Result<Vec<Function>, String> {
    let get = |k: &str| a.0.get(k);
    let base = get("base").map(|b| input::number(b)).transpose()?;
    match (get("object"), get("image"), get("listing")) {
        (Some(o), None, None) => input::object_functions(&read(o)?, base.unwrap_or(0)),
        (None, Some(img), None) => {
            let (base, table) = (base.ok_or("--image needs --base")?, get("regions").ok_or("--image needs --regions")?);
            let (spans, skipped) = input::regions(Path::new(table))?;
            if skipped > 0 {
                eprintln!("note: {skipped} region rows have no recorded size and are not scored");
            }
            let shift = get("shift").map(|s| input::number(s)).transpose()?.unwrap_or(0);
            input::image_functions(&read(img)?, base, shift, &spans)
        }
        (None, None, Some(l)) => {
            let text = String::from_utf8(read(l)?).map_err(|e| e.to_string())?;
            let name = get("name").map_or("listing", String::as_str);
            Ok(vec![input::listing_function(&text, base.unwrap_or(0), name)])
        }
        _ => Err("give exactly one of --object, --image or --listing".to_owned()),
    }
}

fn flag(cli: Option<&String>, ev: Option<Flag>) -> Result<Flag, String> {
    let parsed = match cli.map(String::as_str) {
        None => None,
        Some("off") => Some(Flag::Off),
        Some("T1") => Some(Flag::T1),
        Some("T2") => Some(Flag::T2),
        Some(o) => return Err(format!("--allow-unconfirmed takes off, T1 or T2, not `{o}`")),
    };
    match (parsed, ev) {
        (Some(a), Some(b)) if a != b => Err("--allow-unconfirmed disagrees with the evidence file".to_owned()),
        (a, b) => Ok(a.or(b).unwrap_or(Flag::Off)),
    }
}

fn run(argv: &[String]) -> Result<(), String> {
    let a = parse_args(argv)?;
    let board =
        a.0.get("board").ok_or("--board ID is required (tiers, SPR effects and MMIO windows depend on the board)")?;
    let ctx = Ctx::load(&repo_root(a.0.get("root"))?, board)?;
    let ev = a.0.get("evidence").map_or_else(|| Ok(Evidence::default()), |p| Evidence::read(Path::new(p)))?;
    let flag = flag(a.0.get("allow-unconfirmed"), ev.flag)?;
    let funcs = functions(&a)?;
    if funcs.is_empty() {
        return Err("no function to score".to_owned());
    }
    let (scored, doc) = score(&Run { ctx: &ctx, ev: &ev, flag }, &funcs);
    let text = serde_json::to_string_pretty(&doc).map_err(|e| e.to_string())?;
    match a.0.get("out") {
        Some(p) => fs::write(p, text + "\n").map_err(|e| format!("{p}: {e}"))?,
        None => println!("{text}"),
    }
    for w in &ctx.warnings {
        eprintln!("warning: {w}");
    }
    if !a.0.contains_key("quiet") {
        eprintln!(
            "{} functions on {board}: {}",
            scored.len(),
            doc.pointer("/summary/grades").unwrap_or(&serde_json::Value::Null)
        );
    }
    Ok(())
}

fn main() -> ExitCode {
    let argv: Vec<String> = std::env::args().skip(1).collect();
    match run(&argv) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("aeon-score: {e}");
            ExitCode::from(2)
        }
    }
}
