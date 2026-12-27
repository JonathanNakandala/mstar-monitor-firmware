//! `emu board`: list the profiles, detect the one an image belongs to, validate a profile file.

use crate::board::by_name;
use crate::cli::{BoardArgs, BoardCommand};
use crate::load::read_file;
use emu_machine::{Board, Decision, embedded, embedded_ids};

/// Runs the command.
pub fn run(a: &BoardArgs) -> anyhow::Result<u8> {
    match &a.command {
        BoardCommand::List => {
            for id in embedded_ids() {
                let b = embedded(id).map_err(|e| crate::errors::usage(e.to_string()))?;
                println!("{:<14} {:<8} {}", b.id, b.soc, b.name);
            }
            Ok(0)
        }
        BoardCommand::Detect { flash } => {
            let data = read_file(flash)?;
            match Board::detect_embedded(&data).map_err(|e| crate::errors::usage(e.to_string()))? {
                Decision::Matched(m) => {
                    println!("board {}", m.board);
                    for r in m.reasons {
                        println!("  matched {r}");
                    }
                    Ok(0)
                }
                Decision::Ambiguous(ids) => {
                    println!("ambiguous: {}", ids.join(", "));
                    Ok(1)
                }
                Decision::Unknown(why) => {
                    println!("no board profile: {why}");
                    Ok(1)
                }
            }
        }
        BoardCommand::Events { board } => {
            for line in crate::events_file::list(&by_name(board)?) {
                println!("{line}");
            }
            Ok(0)
        }
        BoardCommand::Validate { profile } => {
            let b = by_name(&profile.to_string_lossy())?;
            println!(
                "{}: valid emu.board/1 profile {} ({}, {} devices)",
                profile.display(),
                b.id,
                b.soc,
                b.devices.len()
            );
            Ok(0)
        }
    }
}
