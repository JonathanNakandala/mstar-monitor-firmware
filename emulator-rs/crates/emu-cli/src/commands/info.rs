//! `emu info <flash>`: size, the first words, and which `registers.json` would be used.

use crate::cli::InfoArgs;
use crate::load::read_file;
use emu_machine::{DESCRIPTOR, registers_path};

fn show(w: Option<u32>) -> String {
    w.map_or_else(|| "-".to_owned(), |w| format!("{w:#010x}"))
}

/// What a run on this image would do about the PM 8051 and its front-end peer: by the detected embedded profile.
fn pm_peer_line(data: &[u8]) -> String {
    let Ok(emu_machine::Decision::Matched(m)) = emu_machine::Board::detect_embedded(data) else {
        return "none (no embedded profile matches this image)".into();
    };
    let Ok(board) = emu_machine::embedded(&m.board).map(crate::pm_flags::apply) else { return "unknown".into() };
    match board.pm_peer() {
        _ if board.pm_peer_disabled() => {
            format!("{}: switched off (--no-pm-peer); the mailbox-hello stub serves the mailbox", m.board)
        }
        Some(p) if p.attach_by_default => format!(
            "{}: attached on every run (PM bank 0 read from this image at {:#x}+{:#x}, key range masked, bank 1 not read; {}); --no-pm-peer switches it off",
            m.board,
            p.flash_offset.value,
            p.length.value,
            if p.acks.is_empty() {
                "evidence-only front end".to_owned()
            } else {
                format!("{} acknowledged posted request(s) [I]", p.acks.len())
            }
        ),
        Some(_) => format!("{}: defined but not attached by default (attach_by_default is false)", m.board),
        None => format!("{}: none (the board has no pm_peer group)", m.board),
    }
}

/// Runs the command.
pub fn run(a: &InfoArgs) -> anyhow::Result<u8> {
    let data = read_file(&a.flash)?;
    let word = |at: usize| data.get(at..at + 4).and_then(|b| <[u8; 4]>::try_from(b).ok()).map(u32::from_le_bytes);
    let fits = if data.len() == 0x0100_0000 { "16 MiB, as required" } else { "NOT 16 MiB" };
    println!("file           {}", a.flash.display());
    println!("size           {} bytes ({fits})", data.len());
    println!("word 0         {}", show(word(0)));
    println!(
        "second slot    {} (descriptor word at {:#x})",
        show(mstar_image::second_slot_word(&data, DESCRIPTOR)),
        DESCRIPTOR + 0x18
    );
    let regs = registers_path().map_or_else(|| "not found".to_owned(), |p| p.display().to_string());
    println!("registers.json {regs}");
    println!("pm peer        {}", pm_peer_line(&data));
    println!("emu            {}", env!("CARGO_PKG_VERSION"));
    Ok(0)
}
