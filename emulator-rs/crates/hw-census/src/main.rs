//! `hw-census regs|strings|static`: see the library docs. Each command rewrites its output file(s) completely.
use hw_census::{banks, bus, decode, headers, listing, regs, statics, strings, table_text};
use std::io::{BufRead, BufReader};
use std::process::ExitCode;

type Res<T> = Result<T, String>;

const USAGE: &str = "usage:
  hw-census regs [--banks BANKS.tsv] --out-dir DIR FAMILY=BUS.jsonl...   (writes soc4_register_census/panel_bytes/panel_decode.tsv)
  hw-census strings --out FILE FAMILY=APP.bin...                       (writes the string census)
  hw-census static --out FILE FAMILY=LISTING.lst...                    (writes the static panel-call census)";

fn split_pair(a: &str) -> Res<(&str, &str)> {
    a.split_once('=').ok_or_else(|| format!("expected FAMILY=PATH, got {a}"))
}

fn flag<'a>(args: &'a [String], name: &str) -> Option<&'a str> {
    args.iter().position(|a| a == name).and_then(|i| args.get(i + 1)).map(String::as_str)
}

fn pairs(args: &[String]) -> Vec<&str> {
    args.iter().filter(|a| a.contains('=')).map(String::as_str).collect()
}

fn read(path: &str) -> Res<Vec<u8>> {
    emu_core::dump::read(path).map_err(|e| format!("{path}: {e}"))
}

fn write(path: &str, text: &str) -> Res<()> {
    std::fs::write(path, text).map_err(|e| format!("{path}: {e}"))
}

fn run_regs(args: &[String]) -> Res<()> {
    let out = flag(args, "--out-dir").ok_or("--out-dir needed")?;
    let names = match flag(args, "--banks") {
        Some(path) => banks::parse_table(&String::from_utf8_lossy(&read(path)?)),
        None => banks::builtin(),
    };
    let (mut census, mut bytes, mut dec) = (Vec::new(), Vec::new(), Vec::new());
    for p in pairs(args) {
        let (family, path) = split_pair(p)?;
        let file = std::fs::File::open(path).map_err(|e| format!("{path}: {e}"))?;
        let mut c = regs::Census::default();
        for line in BufReader::new(file).lines() {
            let line = line.map_err(|e| format!("{path}: {e}"))?;
            if let Some(a) = bus::parse_line(&line) {
                c.add(&a);
            }
        }
        census.extend(regs::census_rows(family, &c, &names));
        bytes.extend(regs::panel_byte_rows(family, &c));
        dec.extend(decode::decode_rows(family, &c, &decode::SINGLE_BLOCK));
        dec.extend(decode::decode_rows(family, &c, &decode::PER_PORT));
    }
    let g = "regs";
    write(&format!("{out}/soc4_register_census.tsv"), &table_text(g, headers::CENSUS, &census))?;
    write(&format!("{out}/soc4_panel_bytes.tsv"), &table_text(g, headers::BYTES, &bytes))?;
    write(&format!("{out}/soc4_panel_decode.tsv"), &table_text(g, headers::DECODE, &dec))
}

fn run_strings(args: &[String]) -> Res<()> {
    let out = flag(args, "--out").ok_or("--out needed")?;
    let mut rows = Vec::new();
    for p in pairs(args) {
        let (family, path) = split_pair(p)?;
        rows.extend(strings::rows(family, &strings::census(&read(path)?)));
    }
    write(out, &table_text("strings", headers::STRINGS, &rows))
}

fn run_static(args: &[String]) -> Res<()> {
    let out = flag(args, "--out").ok_or("--out needed")?;
    let mut rows = Vec::new();
    for p in pairs(args) {
        let (family, path) = split_pair(p)?;
        let code = listing::parse(&String::from_utf8_lossy(&read(path)?));
        for r in
            statics::timing_writes(&code).iter().chain(&statics::link_calls(&code)).chain(&statics::gpio_writes(&code))
        {
            rows.push(r.tsv(family));
        }
    }
    write(out, &table_text("static", headers::STATIC, &rows))
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.first().map(String::as_str) {
        Some("regs") => run_regs(&args),
        Some("strings") => run_strings(&args),
        Some("static") => run_static(&args),
        _ => Err(USAGE.to_string()),
    };
    match result {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("hw-census: {e}");
            ExitCode::FAILURE
        }
    }
}
