//! `edid-modes library` writes the document for the firmware library; `edid-modes decode` reads one EDID file.

use anyhow::{Context, Result};
use clap::{Parser, Subcommand};
use edid_modes::{SCHEMA, edid, library, render, report};
use std::fs;
use std::io::Write as _;
use std::path::PathBuf;

#[derive(Parser)]
#[command(about = "Display modes each monitor firmware advertises, per input")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Scan every image of a firmware library.
    Library {
        /// The `firmware-library` folder.
        #[arg(long, default_value = "firmware-library")]
        root: PathBuf,
        /// Write the JSON document here (standard output otherwise).
        #[arg(long)]
        json: Option<PathBuf>,
        /// Write the Markdown tables here.
        #[arg(long)]
        markdown: Option<PathBuf>,
    },
    /// Decode a binary EDID file (for example one read from a connected monitor).
    Decode {
        /// The file.
        file: PathBuf,
    },
}

fn main() -> Result<()> {
    let mut out = std::io::stdout().lock();
    match Cli::parse().command {
        Command::Library { root, json, markdown } => {
            let doc = library::build(&root)?;
            if let Some(p) = &markdown {
                fs::write(p, render::markdown(&doc))?;
            }
            match json {
                Some(p) => fs::write(p, serde_json::to_string_pretty(&doc)?)?,
                None if markdown.is_none() => writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?,
                None => {}
            }
        }
        Command::Decode { file } => {
            let bytes = emu_core::dump::read(&file).with_context(|| file.display().to_string())?;
            let e = edid::decode(&bytes, 0).context("not an EDID: no header, or shorter than 128 bytes")?;
            // No hash of the raw bytes here: a unit's EDID hashes to something its serial can be searched from.
            let doc = serde_json::json!({"schema": SCHEMA, "edid": report::edid(&e)});
            writeln!(out, "{}", serde_json::to_string_pretty(&doc)?)?;
        }
    }
    Ok(())
}
