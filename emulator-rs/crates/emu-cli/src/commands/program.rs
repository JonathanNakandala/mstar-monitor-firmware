//! `emu run program.elf`: run a program built for a board that needs no firmware, like a program of the host.
//!
//! The program's text goes to stdout unchanged and its exit code (the low 8 bits) is the exit status. Messages of the
//! emulator go to stderr. Status 124 means the instruction limit was reached, 125 that the emulator could not start or
//! continue the program. The board is named by a note in the ELF file (see `docs/bare_runner.md`).

use super::bare::elf::{self, Elf};
use crate::board::by_name;
use crate::errors::usage;
use crate::load::read_file;
use clap::Args;
use emu_aeon_exec::{DIV_ZERO, VECTOR_BASE, VECTOR_STRIDE};
use emu_machine::{BareEnd, BareMachine};
use std::io::{Read, Write};
use std::path::Path;

/// Status when the instruction limit was reached.
const LIMIT: u8 = 124;
/// Status when the emulator could not start or continue the program.
const ERROR: u8 = 125;
/// Instructions between two writes of the console text to stdout.
const SLICE: u64 = 1_000_000;
/// Name and type of the note that names the board.
const NOTE: (&[u8], u32) = (b"AEON\0", 1);

/// Options of `emu run` for an ELF program.
#[derive(Args, Debug, Clone, Default)]
pub struct ProgramArgs {
    /// For a `program.elf`: print the instruction count and the registers at the end.
    #[arg(long)]
    pub stats: bool,
}

/// True if the file can be read and starts with the ELF magic. No firmware image does.
pub fn is_program(path: &Path) -> bool {
    let mut magic = [0; 4];
    std::fs::File::open(path).and_then(|mut f| f.read_exact(&mut magic)).is_ok() && elf::is_elf(&magic)
}

/// Runs the program and returns the exit status. Every failure is printed here, because the status 1 or 2 of an
/// ordinary command error would look like the program's own.
pub fn run(path: &Path, board: &str, limit: u64, args: &ProgramArgs, firmware_option: Option<&str>) -> u8 {
    let result = match firmware_option {
        Some(o) => Err(usage(format!("{o} is for firmware images; {} is an ELF program", path.display()))),
        None => execute(path, board, limit, args),
    };
    result.unwrap_or_else(|e| {
        eprintln!("emu: {e:#}");
        ERROR
    })
}

fn execute(path: &Path, board: &str, limit: u64, args: &ProgramArgs) -> anyhow::Result<u8> {
    let program = elf::parse(&read_file(path)?)?;
    let name = choose_board(&program, board)?;
    let mut m = BareMachine::new(by_name(&name)?).map_err(|e| usage(e.to_string()))?;
    let place = |e: emu_core::EmuError| usage(format!("cannot load the program: {e}"));
    for s in program.segments.iter().filter(|s| !s.data.is_empty()) {
        m.load(s.addr, &s.data).map_err(place)?;
    }
    let sp = m.harness().sp;
    m.start(program.entry, sp, &[]).map_err(place)?;
    // Without a handler of its own, a program that divides by zero would run on in empty memory: stop there instead.
    m.machine.cpu.traps.div_zero = handles(&program, VECTOR_BASE + VECTOR_STRIDE * DIV_ZERO);
    eprintln!("emu: board {} (exists only in the emulator, not a monitor)", m.machine.board().id);

    let mut out = std::io::stdout().lock();
    let mut left = limit;
    let end = loop {
        let part = m.run(left.min(SLICE));
        out.write_all(&m.take_console())?;
        out.flush()?;
        left = left.saturating_sub(part.instructions);
        if part.end != BareEnd::MaxInsns || left == 0 {
            break part.end;
        }
    };
    if args.stats {
        stats(&m, limit - left);
    }
    Ok(match end {
        BareEnd::Exit(code) => code.to_le_bytes()[0],
        BareEnd::Park => 0,
        BareEnd::MaxInsns => {
            eprintln!("emu: stopped after {limit} instructions (--limit) at pc {:#010x}", m.machine.cpu.pc);
            LIMIT
        }
        BareEnd::Fault(e) => {
            eprintln!("emu: the program failed at pc {:#010x}: {e}", m.machine.cpu.pc);
            ERROR
        }
    })
}

/// True if the program has something at `vector`.
fn handles(program: &Elf, vector: u32) -> bool {
    program.segments.iter().any(|s| vector.checked_sub(s.addr).is_some_and(|at| (at as usize) < s.data.len()))
}

/// The board of the note, which `--board` may repeat but not change; without a note, `--board`.
fn choose_board(program: &Elf, given: &str) -> anyhow::Result<String> {
    let noted = program.notes.iter().find_map(|n| board_note(n, program.little));
    match (noted, given) {
        (Some(n), g) if g == "auto" || g == n => Ok(n),
        (Some(n), g) => Err(usage(format!("the program was built for board {n}, not {g}; build it again for {g}"))),
        (None, "auto") => Err(usage("the ELF file does not name its board; name it with --board")),
        (None, g) => Ok(g.to_owned()),
    }
}

/// The board id in the contents of a note segment: the text before the first zero byte of our note's description.
fn board_note(mut bytes: &[u8], little: bool) -> Option<String> {
    let word = |b: &[u8], i: usize| {
        let w: [u8; 4] = b.get(i * 4..i * 4 + 4)?.try_into().ok()?;
        Some(if little { u32::from_le_bytes(w) } else { u32::from_be_bytes(w) })
    };
    loop {
        let (name_len, desc_len, kind) = (word(bytes, 0)? as usize, word(bytes, 1)? as usize, word(bytes, 2)?);
        let desc_at = 12_usize.checked_add(name_len.checked_next_multiple_of(4)?)?;
        let name = bytes.get(12..12_usize.checked_add(name_len)?)?;
        let desc = bytes.get(desc_at..desc_at.checked_add(desc_len)?)?;
        if (name, kind) == NOTE {
            let id = desc.split(|b| *b == 0).next()?;
            return String::from_utf8(id.to_vec()).ok().filter(|s| !s.is_empty());
        }
        bytes = bytes.get(desc_at.checked_add(desc_len.checked_next_multiple_of(4)?)?..)?;
    }
}

fn stats(m: &BareMachine, instructions: u64) {
    eprintln!("emu: {instructions} instructions, pc {:#010x}", m.machine.cpu.pc);
    for (row, regs) in m.machine.cpu.r.chunks(4).enumerate() {
        let cells: Vec<String> =
            regs.iter().enumerate().map(|(i, v)| format!("r{:<2} {v:#010x}", row * 4 + i)).collect();
        eprintln!("  {}", cells.join("  "));
    }
}
