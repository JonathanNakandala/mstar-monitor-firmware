//! `aeon-forms gen | random | forms`: tab separated output for the lane B roundtrip driver.

use aeon_forms::{Purpose, Verdict, generate, walk};
use clap::{Parser, Subcommand};
use std::fmt::Write as _;

#[derive(Parser)]
#[command(about = "AEON R2 instruction generation from the decoder tables")]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Subcommand)]
enum Cmd {
    /// Corner words of every form: `form kind purpose pc hex text verdict`, one per line.
    Gen {
        /// Address of the first word.
        #[arg(long, default_value_t = 0x1000)]
        start: u32,
    },
    /// Seeded random bytes decoded as a disassembler walks them: a `bytes` line, then `pc len text|unknown` lines.
    Random {
        /// Seed (printed back so a failure reproduces).
        #[arg(long, default_value_t = 20_261_220)]
        seed: u64,
        /// Number of random bytes.
        #[arg(long, default_value_t = 200_000)]
        bytes: usize,
        /// Address of the first byte.
        #[arg(long, default_value_t = 0x1000)]
        start: u32,
    },
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

fn main() {
    match Cli::parse().cmd {
        Cmd::Gen { start } => {
            for r in generate(start) {
                let purpose = match r.purpose {
                    Purpose::Canonical => "canonical",
                    Purpose::IgnoredBits => "ignored-bits",
                    Purpose::ReservedBits => "reserved-bits",
                };
                let v: &Verdict = &r.verdict;
                println!(
                    "{}\t{}\t{}\t{:#x}\t{}\t{}\t{}",
                    r.form,
                    r.kind,
                    purpose,
                    r.pc,
                    hex(&r.bytes),
                    r.text,
                    v.label()
                );
            }
        }
        Cmd::Random { seed, bytes, start } => {
            let (data, steps) = walk(seed, bytes, start);
            println!("seed\t{seed}\nbytes\t{}", hex(&data));
            for s in steps {
                println!("{:#x}\t{}\t{}", s.pc, s.len, s.text.as_deref().unwrap_or("unknown"));
            }
        }
    }
}
