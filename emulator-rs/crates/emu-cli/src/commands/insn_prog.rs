//! Program-run options of `emu insn-run` (sequences, control flow, exceptions).
//!
//! * `maxsteps=N`: the step limit of `steps` mode (default 500);
//! * `sr=hex`: SR at the start (the vendor simulator starts a program with 0x8001, the reset core with 1);
//! * `tick_after=N`: the tick timer expires after N executed instructions ([`Cpu::raise_tick`]);
//! * `h<V>=hex`: a handler stub (bytes as hex) written at exception vector V (decimal) before the case, removed after;
//!   the executor's vector address is `VECTOR_BASE + 0x100 * V` (the simulator's is `0x100 * V`);
//! * hex bytes may repeat a unit: `0090*2100` is the two bytes `0090` 2100 times, `+` joins parts (`ab+0090*3`).

use crate::errors::usage;
use emu_aeon_exec::spr::SR;
use emu_aeon_exec::{Cpu, CpuMemory, VECTOR_BASE, VECTOR_STRIDE};
use emu_bus::MemoryMap;
use emu_core::{Addr, Width};

const DEFAULT_STEPS: u32 = 500;
const STUB_ROOM: usize = 0x100;

/// What the extra options asked for.
pub struct ProgOpts {
    /// Instruction limit of `steps` mode.
    pub max_steps: u32,
    /// `(vector address, bytes)` of each handler stub.
    pub handlers: Vec<(u32, Vec<u8>)>,
    /// Instruction count after which the tick timer expires.
    pub tick_after: Option<u32>,
}

impl Default for ProgOpts {
    fn default() -> Self {
        Self { max_steps: DEFAULT_STEPS, handlers: Vec::new(), tick_after: None }
    }
}

/// Whether `name` is one of the options of this file (the quirk table does not know them).
pub fn is_prog_opt(name: &str) -> bool {
    let vector = name.strip_prefix('h').is_some_and(|d| !d.is_empty() && d.chars().all(|c| c.is_ascii_digit()));
    name == "maxsteps" || name == "sr" || name == "tick_after" || vector
}

/// Expands `unit*count` and `+` parts into plain hex.
pub fn expand(text: &str) -> anyhow::Result<String> {
    let mut out = String::new();
    for part in text.split('+') {
        match part.split_once('*') {
            Some((unit, n)) => {
                let n: usize = n.parse().map_err(|_| usage(format!("bad repeat count in {part:?}")))?;
                out.push_str(&unit.repeat(n));
            }
            None => out.push_str(part),
        }
    }
    Ok(out)
}

/// Parses the program options of one case; `hex` turns a hex string into bytes.
pub fn parse(
    opts: &str,
    cpu: &mut Cpu,
    hex: fn(&str) -> anyhow::Result<Vec<u8>>,
    num: fn(&str) -> anyhow::Result<u32>,
) -> anyhow::Result<ProgOpts> {
    let mut p = ProgOpts::default();
    for opt in opts.split(',').filter(|o| !o.is_empty() && *o != "-") {
        let Some((name, value)) = opt.split_once('=') else { continue };
        if !is_prog_opt(name) {
            continue;
        }
        match name {
            "maxsteps" => p.max_steps = value.parse().map_err(|_| usage(format!("bad maxsteps {value:?}")))?,
            "sr" => cpu.sprs.set(SR, num(value)?),
            "tick_after" => p.tick_after = Some(value.parse().map_err(|_| usage(format!("bad tick_after {value:?}")))?),
            _ => {
                let vector: u32 =
                    name.trim_start_matches('h').parse().map_err(|_| usage(format!("bad vector in {name:?}")))?;
                p.handlers.push((VECTOR_BASE + VECTOR_STRIDE * vector, hex(&expand(value)?)?));
            }
        }
    }
    Ok(p)
}

/// Writes the handler stubs (and clears the room after each, so a longer stub of an earlier case does not stay).
pub fn install(map: &mut MemoryMap, p: &ProgOpts) -> anyhow::Result<()> {
    for (at, bytes) in &p.handlers {
        for i in 0..STUB_ROOM.max(bytes.len()) {
            let b = bytes.get(i).copied().unwrap_or(0);
            map.store(Addr::new(at + i as u32), Width::Byte, u32::from(b))?;
        }
    }
    Ok(())
}

/// Removes the handler stubs again.
pub fn clear(map: &mut MemoryMap, p: &ProgOpts) -> anyhow::Result<()> {
    install(
        map,
        &ProgOpts {
            max_steps: 0,
            handlers: p.handlers.iter().map(|(at, _)| (*at, Vec::new())).collect(),
            tick_after: None,
        },
    )
}

/// Whether the pc is still inside the program or one of its handlers.
pub fn running(pc: u32, code: std::ops::Range<u32>, p: &ProgOpts) -> bool {
    code.contains(&pc) || p.handlers.iter().any(|(at, _)| (*at..*at + STUB_ROOM as u32).contains(&pc))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn repeat_syntax_expands() {
        assert_eq!(expand("ab+0090*3+cd").unwrap(), "ab009000900090cd");
        assert!(expand("00*x").is_err());
    }

    #[test]
    fn option_names() {
        assert!(is_prog_opt("h14") && is_prog_opt("maxsteps") && is_prog_opt("sr"));
        assert!(!is_prog_opt("steps") && !is_prog_opt("h"));
    }
}
