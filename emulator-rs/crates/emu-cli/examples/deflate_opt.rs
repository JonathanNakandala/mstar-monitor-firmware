//! Compress a file to raw DEFLATE with the slow, optimal encoder `emu-deflate`, and check that it unpacks again.
//!
//! `deflate_opt IN OUT [--iterations N] [--rounds N] [--chain N] [--stats]`. Prints the sizes and the time; `OUT` is the raw
//! stream (no header, no trailer). The same input always
//! gives the same stream.
#![allow(clippy::print_stdout, clippy::indexing_slicing)]
use anyhow::{Context, Result, bail};
use emu_deflate::{Options, compress, describe, inflate};
use std::time::Instant;

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (Some(input), Some(output)) = (args.first(), args.get(1)) else {
        bail!(
            "usage: deflate_opt IN OUT [--iterations N] [--rounds N] [--chain N] [--dp 0|1] [--chunk N] [--max-block N] [--min-block N] [--lit-pen F] [--match-pen F] [--short-pen F] [--block-pen F]"
        )
    };
    let mut opt = Options::default();
    let mut i = 2;
    while i < args.len() {
        let raw = args.get(i + 1).context("missing value")?;
        let v: usize = raw.parse().unwrap_or(0);
        let f: f64 = raw.parse().unwrap_or(0.0);
        match args[i].as_str() {
            "--iterations" => opt.iterations = v as u32,
            "--rounds" => opt.rounds = v as u32,
            "--chain" => opt.max_chain = v,
            "--dp" => opt.dp_split = v != 0,
            "--chunk" => opt.chunk = v,
            "--max-dist" => opt.max_dist = v,
            "--max-block" => opt.max_block_symbols = v,
            "--min-block" => opt.min_block_symbols = v,
            "--lit-pen" => opt.lit_pen = f,
            "--match-pen" => opt.match_pen = f,
            "--short-pen" => opt.short_pen = f,
            "--block-pen" => opt.block_pen = f,
            other => bail!("unknown option {other}"),
        }
        i += 2;
    }
    let data = emu_core::dump::read(input).with_context(|| input.clone())?;
    let t = Instant::now();
    let stream = compress(&data, &opt);
    let secs = t.elapsed().as_secs_f64();
    let (back, used) = inflate(&stream)?;
    if back != data || used != stream.len() {
        bail!("round trip failed");
    }
    std::fs::write(output, &stream)?;
    println!("stats {:?}", describe(&stream)?);
    println!("input {} bytes, stream {} bytes, {secs:.1} s, round trip ok, options {opt:?}", data.len(), stream.len());
    Ok(())
}
