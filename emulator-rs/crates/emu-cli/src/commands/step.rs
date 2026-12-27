//! `emu step N [--trace] [--trace-insn]`: block-granular stepping, one trace line per block and optionally one per
//! instruction.

use crate::cli::StepArgs;
use crate::exec::stop;
use crate::{format, load};
use emu_aeon_decode::decode;
use emu_core::Addr;
use emu_machine::Machine;

fn first_insn(m: &Machine, pc: u32) -> String {
    let bytes = m.read_memory(pc, 4).unwrap_or_default();
    match decode(Addr::new(pc), &bytes) {
        Ok((insn, _)) => insn.to_string(),
        Err(_) => "?".to_owned(),
    }
}

/// The instructions a block starting at `pc` can run, in order: `(address, text)` for up to 64 of them. The block runs
/// the first `icount delta` of these (a taken branch ends it).
fn listing(m: &Machine, pc: u32) -> Vec<(u32, String)> {
    let bytes = m.read_memory(pc, 64 * 4).or_else(|_| m.read_memory(pc, 4)).unwrap_or_default();
    let (mut out, mut at) = (Vec::new(), 0usize);
    while out.len() < 64 {
        let Some(window) = bytes.get(at..) else { break };
        let Ok((insn, len)) = decode(Addr::new(pc.wrapping_add(at as u32)), window) else { break };
        out.push((pc.wrapping_add(at as u32), insn.to_string()));
        at += len;
    }
    out
}

/// Runs the command.
pub fn run(a: &StepArgs) -> anyhow::Result<u8> {
    let mut m = load::machine(&a.image)?;
    if !a.trace && !a.trace_insn {
        m.step(a.count).map_err(|e| stop(&m, e))?;
        println!("{}", format::summary(&m));
        return Ok(0);
    }
    let target = m.cpu.icount.saturating_add(a.count);
    while m.cpu.icount < target {
        m.pass_top().map_err(|e| stop(&m, e))?;
        let (pc, before) = (m.cpu.pc, m.cpu.icount);
        let text = first_insn(&m, pc);
        let listing = if a.trace_insn { listing(&m, pc) } else { Vec::new() };
        let go = m.pass_body().map_err(|e| stop(&m, e))?;
        let done = m.cpu.icount - before;
        println!("{before:>12} {pc:#010x}  {text}  (+{done})");
        for (n, (at, text)) in listing.iter().take(done as usize).enumerate() {
            println!("{:>12} {at:#010x}    {text}", before + n as u64 + 1);
        }
        if !go {
            break;
        }
    }
    println!("{}", format::summary(&m));
    Ok(0)
}
