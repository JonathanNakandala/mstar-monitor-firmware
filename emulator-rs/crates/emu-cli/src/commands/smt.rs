//! `emu smt alu --row <id|all> [--out DIR]`: write the Rust-side SMT-fragment of an ALU row (`<row>.rust.smt2`).
//! The fragments come from the executor's own pure core run over `emu-smt` terms; see the `emu-smt` crate docs for the
//! variable and output naming shared with the reference emulator's `sinc_to_smt`.

use crate::errors::usage;
use clap::{Args, Subcommand};
use emu_smt::Quirks;
use emu_smt::env::emit;
use emu_smt::rows::{ROWS, find};
use std::path::PathBuf;

/// `emu smt`.
#[derive(Args, Debug)]
pub struct SmtArgs {
    /// What to emit.
    #[command(subcommand)]
    pub command: SmtCommand,
}

/// The `emu smt` verbs.
#[derive(Subcommand, Debug)]
pub enum SmtCommand {
    /// Write one file (`NAME.rust.smt2`) per arithmetic instruction.
    Alu(AluArgs),
}

/// `emu smt alu`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads no files. Writes only `*.rust.smt2` files in the folder of `--out`, or `.mstarfw/smt`; none with `--list`."
)]
pub struct AluArgs {
    /// The instruction (`bn.add`), or `all`.
    #[arg(long, required_unless_present = "list")]
    pub row: Option<String>,
    /// Folder to write to (default: `.mstarfw/smt`).
    #[arg(long)]
    pub out: Option<PathBuf>,
    /// Leave out that `bn.mul` also writes the upper half of its result.
    #[arg(long)]
    pub no_mul_sets_high: bool,
    /// List the instructions and write nothing.
    #[arg(long)]
    pub list: bool,
}

fn default_out() -> PathBuf {
    PathBuf::from(".mstarfw/smt")
}

/// Runs the command.
pub fn run(a: &SmtArgs) -> anyhow::Result<u8> {
    let SmtCommand::Alu(a) = &a.command;
    if a.list {
        for r in ROWS {
            println!("{}", r.name);
        }
        return Ok(0);
    }
    let want = a.row.as_deref().unwrap_or("all");
    let rows: Vec<_> = if want == "all" {
        ROWS.iter().collect()
    } else {
        vec![find(want).ok_or_else(|| usage(format!("{want:?} is not an in-scope row (see --list)")))?]
    };
    let dir = a.out.clone().unwrap_or_else(default_out);
    std::fs::create_dir_all(&dir)?;
    let quirks = Quirks { mul_sets_high: !a.no_mul_sets_high, ..Quirks::default() };
    for r in &rows {
        let path = dir.join(format!("{}.rust.smt2", r.id()));
        std::fs::write(&path, emit(r, &quirks))?;
        println!("{}", path.display());
    }
    Ok(0)
}
