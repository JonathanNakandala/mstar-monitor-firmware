//! `emu boot`: run to the application entry and print the milestones.

use crate::cli::BootArgs;
use crate::{exec, format, load};
use emu_machine::Status;

/// Runs the command.
pub fn run(a: &BootArgs) -> anyhow::Result<u8> {
    // Only a named profile can have guessed boot addresses (`generic-mstar`, a `board new` draft).
    if a.image.board != "auto" && crate::board::by_name(&a.image.board)?.status("boot") == Some(Status::Guess) {
        return super::boot_guess::run(a);
    }
    let cached = if a.cache.cache { crate::cached::boot_lines(&a.image) } else { None };
    let (m, lines) = if let Some(done) = cached {
        done
    } else {
        let mut m = load::machine(&a.image)?;
        let lines = exec::boot(&mut m)?;
        (m, lines)
    };
    for (name, icount, pc) in lines {
        println!("{name:<8} entry at icount {icount:>12}  pc {pc:#010x}");
    }
    println!("{}", format::summary(&m));
    println!("flash reads {}  dma entries {}", m.flash_reads().len(), m.dma_log().len());
    Ok(0)
}
