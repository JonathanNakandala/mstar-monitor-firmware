//! `emu bare`: load a freestanding AEON program on a bare-program board (`bare-aeon`) and run it, no firmware.
//!
//! Exit status: 0 the program parked or wrote exit code 0; 1 fault; 2 usage; 3 instruction budget used up; 4 exit code
//! other than 0; 5 an ABI violation under `--abi-check`. Documented in `emulator-rs/docs/bare_runner.md` and
//! `emulator-rs/docs/abi_check.md`; JSON schema `emu.bare/1` (`emu.bare.vectors/1` with `--vectors`).

mod abi;
mod abi_json;
mod batch;
pub(super) mod elf;
mod exec;
mod report;
mod symbols;
mod vectors;

use crate::board::by_name;
use crate::cli_hw::word;
use crate::errors::usage;
use crate::load::read_file;
use clap::{Args, ValueEnum};
use emu_machine::BareMachine;
use report::{Dump, Loaded};
use std::path::PathBuf;

/// How the image is laid out.
#[derive(ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    /// Look at the file.
    Auto,
    /// A raw binary, copied to `--load`.
    Raw,
    /// An AEON ELF file, which says itself where it goes.
    Elf,
}

/// `emu bare`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct BareArgs {
    /// The program: an AEON ELF file or a raw binary.
    pub image: PathBuf,
    /// Kind of file.
    #[arg(long, value_enum, default_value = "auto")]
    pub format: Format,
    /// Address to copy a raw binary to (default: the board's).
    #[arg(long, value_parser = word)]
    pub load: Option<u32>,
    /// Address to start at (default: the ELF file's own, or `--load`).
    #[arg(long, value_parser = word)]
    pub entry: Option<u32>,
    /// First value of the stack pointer (default: the board's).
    #[arg(long, value_parser = word)]
    pub sp: Option<u32>,
    /// Set a register at the start, `rN=VALUE` (repeatable). r3 and up are the arguments of a function.
    #[arg(long = "arg", value_name = "rN=VALUE", value_parser = reg_arg)]
    pub args: Vec<(u8, u32)>,
    /// Stop after this many instructions, with exit status 3.
    #[arg(long, default_value_t = 10_000_000)]
    pub max_insns: u64,
    /// The made-up board: an id or a profile file. Boards of monitors do not work here.
    #[arg(long, default_value = "bare-aeon", value_name = "ID|FILE")]
    pub board: String,
    /// Also print `LEN` bytes of memory at `ADDR` after the run (repeatable).
    #[arg(long, value_name = "ADDR:LEN", value_parser = dump_arg)]
    pub dump: Vec<(u32, usize)>,
    /// Print one JSON object instead of text.
    #[arg(long)]
    pub json: bool,
    /// The vector, ABI-monitor and report options.
    #[command(flatten)]
    pub rig: RigArgs,
}

/// `emu bare` options of the vector runner and the ABI monitor.
#[derive(Args, Debug)]
pub struct RigArgs {
    /// Run the program once for each set of inputs in this file (`emu.vectors/1`, JSON or TSV). See
    /// `emulator-rs/docs/bare_runner.md`.
    #[arg(long, value_name = "FILE")]
    pub vectors: Option<PathBuf>,
    /// Check that the function at `--abi-fn` keeps the rules for registers and stack at every call and return. Exit
    /// status 5 if not. See `emulator-rs/docs/abi_check.md`.
    #[arg(long)]
    pub abi_check: bool,
    /// The function to check: an address, or a name from an ELF file (default: where the program starts).
    #[arg(long, value_name = "ADDR|NAME")]
    pub abi_fn: Option<String>,
    /// How many words above the stack pointer count as arguments of the function.
    #[arg(long, default_value_t = 16, value_name = "N")]
    pub abi_stack_words: u32,
    /// With `--vectors`: report all 32 registers for each set, not only r3 and r4.
    #[arg(long)]
    pub all_registers: bool,
}

/// The address the monitor watches.
fn abi_target(a: &BareArgs, r: &RigArgs, bytes: &[u8], loaded: &Loaded) -> anyhow::Result<u32> {
    match r.abi_fn.as_deref() {
        None => Ok(loaded.entry),
        Some(t) => word(t)
            .or_else(|_| {
                symbols::lookup(bytes, t).ok_or_else(|| {
                    usage(format!("--abi-fn {t}: not an address, and no such symbol in {}", a.image.display()))
                })
            })
            .map_err(|e: anyhow::Error| e),
    }
}

fn reg_arg(text: &str) -> Result<(u8, u32), String> {
    let (reg, value) = text.split_once('=').ok_or("expected rN=VALUE")?;
    let n: u8 =
        reg.strip_prefix('r').and_then(|n| n.parse().ok()).filter(|n| (1..32).contains(n)).ok_or("register r1..r31")?;
    Ok((n, word(value)?))
}

fn dump_arg(text: &str) -> Result<(u32, usize), String> {
    let (addr, len) = text.split_once(':').ok_or("expected ADDR:LEN")?;
    Ok((word(addr)?, word(len)? as usize))
}

fn place(m: &mut BareMachine, a: &BareArgs, bytes: &[u8]) -> anyhow::Result<Loaded> {
    let h = *m.harness();
    let elf = match a.format {
        Format::Raw => false,
        Format::Elf => true,
        Format::Auto => elf::is_elf(bytes),
    };
    let fail = |e: emu_core::EmuError| usage(format!("cannot place the image: {e}"));
    let (format, order, entry, ranges) = if elf {
        if a.load.is_some() {
            return Err(usage("--load applies to raw images; an ELF carries its addresses"));
        }
        let e = elf::parse(bytes)?;
        let mut ranges = Vec::new();
        for s in e.segments.iter().filter(|s| !s.data.is_empty()) {
            m.load(s.addr, &s.data).map_err(fail)?;
            ranges.push((s.addr, s.data.len()));
        }
        ("elf", Some(if e.little { "little" } else { "big" }), a.entry.unwrap_or(e.entry), ranges)
    } else {
        let load = a.load.unwrap_or(h.load);
        m.load(load, bytes).map_err(fail)?;
        ("raw", None, a.entry.unwrap_or(load), vec![(load, bytes.len())])
    };
    let sp = a.sp.unwrap_or(h.sp);
    m.start(entry, sp, &a.args).map_err(fail)?;
    Ok(Loaded {
        path: a.image.display().to_string(),
        format,
        header_order: order,
        entry,
        sp,
        ranges,
        args: a.args.clone(),
    })
}

/// Runs the command.
pub fn run(a: &BareArgs) -> anyhow::Result<u8> {
    let bytes = read_file(&a.image)?;
    if let Some(path) = &a.rig.vectors {
        let text = std::fs::read_to_string(path).map_err(|e| usage(format!("cannot read {}: {e}", path.display())))?;
        return batch::run(a, &a.rig, &bytes, &vectors::parse(&text)?);
    }
    let board = by_name(&a.board)?;
    let mut m = BareMachine::new(board).map_err(|e| usage(e.to_string()))?;
    let loaded = place(&mut m, a, &bytes)?;
    let target = if a.rig.abi_check { Some(abi_target(a, &a.rig, &bytes, &loaded)?) } else { None };
    let mut mon = target.map(|t| abi::Monitor::new(t, a.rig.abi_stack_words));
    let result = exec::run(&mut m, a.max_insns, mon.as_mut());
    let dumps: Vec<Dump> = a.dump.iter().map(|&(addr, len)| (addr, len, m.dump(addr, len).ok())).collect();
    let mut status = report::status(&result.end);
    if let (Some(mon), Some(t)) = (&mon, target) {
        if status == 0 && mon.violation_total() > 0 {
            status = 5;
        }
        if a.json {
            let mut doc = report::json(&m, &result, &loaded, &dumps);
            abi_json::insert(&mut doc, "abi", abi_json::json(mon, t));
            println!("{doc}");
        } else {
            print!("{}{}", report::text(&m, &result, &loaded, &dumps), abi_json::text(mon, t));
        }
    } else if a.json {
        println!("{}", report::json(&m, &result, &loaded, &dumps));
    } else {
        print!("{}", report::text(&m, &result, &loaded, &dumps));
    }
    Ok(status)
}
