//! `emu-fuzz`: coverage-guided input fuzzing inside the emulator only (no device, no network).
//!
//! `emu-fuzz run --mode guided|blind --image FILE --board ID --out DIR [--insns N] [--seconds N] [--seed N] [--stack]`
//! `emu-fuzz replay --image FILE --board ID --out DIR [--stack] CASE.jsonl...` replays from a fresh boot.
//! `emu-fuzz verify --image FILE --board ID --out DIR` replays every corpus path from boot and counts its coverage.
// `Value` indexing gives null for a missing field and does not panic; the objects written to are built here.
#![allow(clippy::indexing_slicing)]

mod actions;
mod fuzz;
mod harness;
mod mutate;
mod report;
mod repro;
mod rng;
mod store;

use harness::{Harness, Heartbeat};
use serde_json::Value;
use std::collections::{BTreeMap, HashSet};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

/// A request that runs longer than this ends the process, with the request written to `OUT/wall-timeout.json`.
const STUCK: u64 = 900;

fn watchdog(beat: Heartbeat, out: PathBuf) {
    std::thread::spawn(move || {
        loop {
            std::thread::sleep(std::time::Duration::from_secs(10));
            let late = beat.lock().ok().filter(|b| b.0.elapsed().as_secs() > STUCK).map(|b| b.1.clone());
            if let Some(line) = late {
                let _ = std::fs::write(out.join("wall-timeout.json"), line);
                std::process::exit(3);
            }
        }
    });
}

fn verify(h: &mut Harness, out: &Path) -> Result<(), String> {
    let text = std::fs::read_to_string(out.join("corpus.jsonl")).map_err(|e| e.to_string())?;
    let claimed: HashSet<u32> = std::fs::read_to_string(out.join("cov.txt"))
        .map_err(|e| e.to_string())?
        .lines()
        .filter_map(|l| u32::from_str_radix(l, 16).ok())
        .collect();
    let mut cover = HashSet::new();
    let (mut paths, mut findings) = (0, 0);
    for line in text.lines() {
        let v: Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
        let ops = v["ops"].as_array().cloned().unwrap_or_default();
        let found = repro::replay(h, &repro::Case { ops, liveness: false }, Some(&mut cover));
        paths += 1;
        if let Some((f, _)) = found {
            findings += 1;
            println!("path {paths}: {} {}", f.kind, f.signature);
        }
    }
    let mut pcs: Vec<u32> = cover.iter().copied().collect();
    pcs.sort_unstable();
    let text: String = report::addresses(&pcs);
    std::fs::write(out.join("cov_replayed.txt"), text).map_err(|e| e.to_string())?;
    println!(
        "paths={paths} findings={findings} replayed={} claimed={} claimed_and_replayed={}",
        cover.len(),
        claimed.len(),
        claimed.intersection(&cover).count()
    );
    Ok(())
}

fn run() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let command = args.next().ok_or("run, replay or verify")?;
    let (mut opts, mut files, mut stack) = (BTreeMap::new(), Vec::new(), false);
    while let Some(a) = args.next() {
        if a == "--stack" {
            stack = true;
        } else if let Some(name) = a.strip_prefix("--") {
            opts.insert(name.to_owned(), args.next().ok_or(format!("--{name} needs a value"))?);
        } else {
            files.push(PathBuf::from(a));
        }
    }
    let need = |n: &str| opts.get(n).cloned().ok_or(format!("--{n} is required"));
    let number = |n: &str, or: u64| opts.get(n).map_or(Ok(or), |v| v.parse().map_err(|_| format!("--{n}: a number")));
    let out = PathBuf::from(need("out")?);
    std::fs::create_dir_all(&out).map_err(|e| e.to_string())?;
    let cache = opts.get("cache").map_or_else(|| out.join("cache"), PathBuf::from);
    let mut h = Harness::new(&out.join("scratch"), &cache, &need("image")?, &need("board")?, stack)?;
    watchdog(h.beat.clone(), out.clone());
    match command.as_str() {
        "run" => {
            let o = fuzz::Options {
                guided: match need("mode")?.as_str() {
                    "guided" => true,
                    "blind" => false,
                    m => return Err(format!("--mode {m}: guided or blind")),
                },
                seed: number("seed", 1)?,
                insns: number("insns", u64::MAX)?,
                seconds: number("seconds", 600)?,
            };
            fuzz::run(h, &out, &o)
        }
        "replay" => {
            for f in files {
                let case = repro::read(&f).map_err(|e| format!("{}: {e}", f.display()))?;
                match repro::replay(&mut h, &case, None) {
                    Some((x, n)) => println!("{}: {} at op {n}: {}", f.display(), x.kind, x.signature),
                    None => println!("{}: no finding", f.display()),
                }
            }
            Ok(())
        }
        "verify" => verify(&mut h, &out),
        c => Err(format!("unknown command {c}")),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("emu-fuzz: {e}");
            ExitCode::FAILURE
        }
    }
}
