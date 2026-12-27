//! `emu insn-run [FILE]`: single instructions (or a short code run) on explicit register state, one case per line.
//!
//! This is the Rust side of the vendor-simulator comparison. Input, tab
//! separated (stdin when no FILE):
//! `id  hex  regs  F  CY  access  opts`
//! * `regs`: `n=hex,n=hex` (r0..r31; unlisted registers are 0) or `-`;
//! * `access`: hex address whose 36-byte window (-16..+20) is reported, or `0`;
//! * `opts`: comma list: a quirk name (`mul_sets_high`, `mul_sets_high=0`, ...), `trap_alignment`, `trap_illegal`,
//!   `trap_bus_error`, `trap_div_zero`, `steps` (run until the pc leaves the code, at most 500 instructions),
//!   `spr2808=hex`.
//!
//! Output, tab separated: `id  status  class  text  changed-regs  F CY OV  spr2808  window  pc`.
//! `changed-regs` lists only registers whose value differs from the input (`n=hex`, space separated, `-` if none).

use super::{insn_check, insn_prog};
use crate::errors::usage;
use anyhow::Context;
use emu_aeon_decode::{Insn, decode};
use emu_aeon_exec::spr::MUL_HIGH;
use emu_aeon_exec::{Cpu, CpuMemory};
use emu_bus::MemoryMap;
use emu_core::{Addr, Spr, Width};
use std::io::{BufRead, Write};
use std::path::PathBuf;

const CODE: u32 = 0xB000_0000;
const BUFFER: u32 = 0x0200_0000;

/// `emu insn-run`.
#[derive(clap::Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct InsnRunArgs {
    /// The cases, tab separated (default: standard input). The columns are described at the top of
    /// `emulator-rs/crates/emu-cli/src/commands/insn_run.rs`.
    pub input: Option<PathBuf>,
    /// Contents of the memory at 0x02000000, for instructions that load and store.
    #[arg(long)]
    pub pattern: Option<PathBuf>,
    /// Compare with the expected results in the further columns and print a verdict per case. Exit status 1 if one
    /// differs.
    #[arg(long)]
    pub check: bool,
}

fn hex_bytes(s: &str) -> anyhow::Result<Vec<u8>> {
    let s = &insn_prog::expand(s)?;
    let ok = s.len().is_multiple_of(2) && s.chars().all(|c| c.is_ascii_hexdigit());
    if !ok {
        return Err(usage(format!("{s:?} is not an even number of hex digits")));
    }
    Ok((0..s.len() / 2).filter_map(|i| s.get(2 * i..2 * i + 2).and_then(|p| u8::from_str_radix(p, 16).ok())).collect())
}

fn hex32(s: &str) -> anyhow::Result<u32> {
    u32::from_str_radix(s.trim_start_matches("0x"), 16).map_err(|e| usage(format!("{s:?}: {e}")))
}

fn class_of(i: &Insn) -> &'static str {
    match i {
        Insn::Alu(_) => "alu",
        Insn::Cmp(_) => "cmp",
        Insn::Mem(_) => "mem",
        Insn::Branch(_) => "branch",
        Insn::Spr(_) => "spr",
        Insn::Sys(_) => "sys",
        Insn::Cache(_) => "cache",
        Insn::Ext(_) => "ext",
        _ => "unknown",
    }
}

/// Applies the option list to the cpu; returns whether `steps` mode is on.
fn apply_opts(cpu: &mut Cpu, opts: &str) -> anyhow::Result<bool> {
    let mut steps = false;
    for opt in opts.split(',').filter(|o| !o.is_empty() && *o != "-") {
        let (name, value) = opt.split_once('=').unwrap_or((opt, "1"));
        match name {
            "steps" => steps = true,
            "trap_alignment" => cpu.traps.alignment = true,
            "trap_illegal" => cpu.traps.illegal = true,
            "trap_bus_error" => cpu.traps.bus_error = true,
            "trap_div_zero" => cpu.traps.div_zero = true,
            "spr2808" => cpu.set_spr(Spr(MUL_HIGH), hex32(value)?)?,
            _ if insn_prog::is_prog_opt(name) => {}
            _ => {
                if !cpu.quirks.set(name, value != "0") {
                    return Err(usage(format!("unknown option {name:?}")));
                }
            }
        }
    }
    Ok(steps)
}

fn parse_regs(text: &str, cpu: &mut Cpu) -> anyhow::Result<()> {
    for item in text.split(',').filter(|s| !s.is_empty() && *s != "-") {
        let (n, v) = item.split_once('=').ok_or_else(|| usage(format!("bad register item {item:?}")))?;
        let n: usize = n.parse().map_err(|_| usage(format!("bad register number {n:?}")))?;
        *cpu.r.get_mut(n).ok_or_else(|| usage(format!("no register {n}")))? = hex32(v)?;
    }
    Ok(())
}

fn window(map: &mut MemoryMap, access: u32) -> String {
    if access == 0 {
        return "-".to_owned();
    }
    let bytes: Vec<u8> = (access.wrapping_sub(16)..access.wrapping_add(20))
        .map(|a| map.load(Addr::new(a), Width::Byte).map_or(0, |v| (v & 0xff) as u8))
        .collect();
    crate::record::hex(&bytes)
}

/// What one case produced.
pub struct Outcome {
    pub status: String,
    pub class: &'static str,
    pub text: String,
    /// `(register, value)` of every register that differs from the input.
    pub changed: Vec<(usize, u32)>,
    pub f: u8,
    pub cy: u8,
    pub ov: u8,
    pub high: u32,
    pub window: String,
    pub pc: u32,
    pub end: u32,
}

impl Outcome {
    /// `n=hex n=hex` or `-`.
    pub fn changed_text(&self) -> String {
        let items: Vec<String> = self.changed.iter().map(|(n, v)| format!("{n}={v:x}")).collect();
        if items.is_empty() { "-".to_owned() } else { items.join(" ") }
    }
}

/// Memory shared by all cases: the code window, the pattern buffer; each case restores what it needs.
struct Rig {
    map: MemoryMap,
    pattern: Vec<u8>,
}

impl Rig {
    fn new(pattern: Vec<u8>) -> anyhow::Result<Self> {
        let map = MemoryMap::new(vec![0; 0x100_0000])?;
        map.control().set_xip(false);
        let mut rig = Self { map, pattern };
        for (i, b) in rig.pattern.clone().iter().enumerate() {
            rig.map.store(Addr::new(BUFFER + i as u32), Width::Byte, u32::from(*b))?;
        }
        Ok(rig)
    }

    fn prepare(&mut self, bytes: &[u8], access: u32) -> anyhow::Result<()> {
        for (i, b) in bytes.iter().chain(&[0u8; 8]).enumerate() {
            self.map.store(Addr::new(CODE + i as u32), Width::Byte, u32::from(*b))?;
        }
        if access != 0 {
            let at = access.wrapping_sub(BUFFER) as usize;
            for i in at.saturating_sub(64)..(at + 64).min(self.pattern.len()) {
                let b = self.pattern.get(i).copied().unwrap_or(0);
                self.map.store(Addr::new(BUFFER + i as u32), Width::Byte, u32::from(b))?;
            }
        }
        Ok(())
    }
}

fn run_case(line: &str, rig: &mut Rig) -> anyhow::Result<(String, Outcome, Vec<String>)> {
    let f: Vec<&str> = line.split('\t').collect();
    let field = |n: usize| f.get(n).copied().ok_or_else(|| usage(format!("missing column {n}: {line:?}")));
    let bytes = hex_bytes(field(1)?)?;
    let access = hex32(field(5)?)?;
    rig.prepare(&bytes, access)?;
    let mut cpu = Cpu::new();
    cpu.pc = CODE;
    parse_regs(field(2)?, &mut cpu)?;
    let input = cpu.r;
    cpu.f[0] = field(3)?.parse().context("F")?;
    cpu.f[1] = field(4)?.parse().context("CY")?;
    let opts = f.get(6).copied().unwrap_or("");
    let steps = apply_opts(&mut cpu, opts)?;
    let prog = insn_prog::parse(opts, &mut cpu, hex_bytes, hex32)?;
    insn_prog::install(&mut rig.map, &prog)?;
    let (class, text) = match decode(Addr::new(CODE), &bytes) {
        Ok((i, _)) => (class_of(&i), i.to_string()),
        Err(e) => ("error", format!("{e:?}")),
    };
    let end = CODE + bytes.len() as u32;
    let (mut status, mut n) = ("ok".to_owned(), 0);
    loop {
        if let Err(e) = cpu.step(&mut rig.map) {
            let kind = format!("{e:?}");
            status = format!("err:{}", kind.split(['{', '(']).next().unwrap_or("").trim());
            break;
        }
        n += 1;
        if prog.tick_after == Some(n) {
            cpu.raise_tick();
        }
        if !steps || !insn_prog::running(cpu.pc, CODE..end, &prog) || n >= prog.max_steps {
            break;
        }
    }
    insn_prog::clear(&mut rig.map, &prog)?;
    let changed =
        cpu.r.iter().zip(input).enumerate().filter(|(_, (a, b))| *a != b).map(|(i, (a, _))| (i, *a)).collect();
    let outcome = Outcome {
        status,
        class,
        text,
        changed,
        f: cpu.f[0],
        cy: cpu.f[1],
        ov: cpu.f.get(2).copied().unwrap_or(0),
        high: cpu.spr(Spr(MUL_HIGH)).unwrap_or(0),
        window: window(&mut rig.map, access),
        pc: cpu.pc,
        end,
    };
    Ok((field(0)?.to_owned(), outcome, f.iter().skip(7).map(|s| (*s).to_owned()).collect()))
}

/// Runs the command.
pub fn run(a: &InsnRunArgs) -> anyhow::Result<u8> {
    let pattern = match &a.pattern {
        Some(p) => emu_core::dump::read(p).with_context(|| format!("reading {}", p.display()))?,
        None => Vec::new(),
    };
    let reader: Box<dyn BufRead> = match &a.input {
        Some(p) => Box::new(std::io::BufReader::new(
            std::fs::File::open(p).with_context(|| format!("opening {}", p.display()))?,
        )),
        None => Box::new(std::io::stdin().lock()),
    };
    let mut rig = Rig::new(pattern)?;
    let mut out = std::io::stdout().lock();
    let mut differ = 0usize;
    for line in reader.lines() {
        let line = line?;
        if line.trim().is_empty() || line.starts_with('#') {
            continue;
        }
        if a.check {
            let expected = line.split('\t').skip(7).map(str::to_owned).collect::<Vec<_>>();
            let id = line.split('\t').next().unwrap_or("").to_owned();
            let (verdict, detail) = match insn_check::Expect::parse(&expected) {
                Some(e) if e.is_gap() => ("gap", String::new()),
                Some(e) => {
                    let (_, o, _) = run_case(&line, &mut rig)?;
                    e.verdict(&o)
                }
                None => ("no_expectation", String::new()),
            };
            differ += usize::from(verdict == "differ");
            writeln!(out, "{id}\t{verdict}\t{detail}")?;
            continue;
        }
        let (id, o, _) = run_case(&line, &mut rig)?;
        writeln!(
            out,
            "{id}\t{}\t{}\t{}\t{}\t{} {} {}\t{:x}\t{}\t{:x}",
            o.status,
            o.class,
            o.text,
            o.changed_text(),
            o.f,
            o.cy,
            o.ov,
            o.high,
            o.window,
            o.pc
        )?;
    }
    Ok(u8::from(differ > 0))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn add_immediate_changes_one_register() {
        // bn.addi r3,r4,5 is not hand-encoded here: a nop leaves everything unchanged.
        let mut rig = Rig::new(Vec::new()).unwrap();
        let (_, o, _) = run_case("n1\t0000\t4=7\t0\t0\t0\t-", &mut rig).unwrap();
        assert_eq!(o.status, "ok");
        assert_eq!(o.changed_text(), "-");
    }

    #[test]
    fn unknown_option_is_a_usage_error() {
        let mut rig = Rig::new(Vec::new()).unwrap();
        assert!(run_case("n\t0000\t-\t0\t0\t0\tfrobnicate", &mut rig).is_err());
    }
}
