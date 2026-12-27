//! The machine's part of a flight-recorder report: registers, a best-effort call stack and the last blocks of
//! instructions, as text. Only what the CPU model holds is printed: register values, addresses and decoded code. No memory
//! dump: of the stack only the words that look like return addresses (the instruction before them is a call) are named, and
//! no key or secure region is emulated at all.

use emu_aeon_decode::{Insn, decode, reg_use};
use emu_core::Addr;
use emu_machine::{Machine, statefile};
use std::fmt::Write;

/// Blocks listed at most, newest last.
const BLOCKS: usize = 40;
/// Instructions listed at most over all blocks.
const INSNS: usize = 240;
/// Stack words looked at from r1 up.
const STACK_WORDS: u32 = 192;
/// Return addresses named at most.
const FRAMES: usize = 24;

/// The instructions from `pc`, each as `(address, text, is a branch)`, up to `n` or the first branch.
fn disasm(m: &Machine, pc: u32, n: usize) -> Vec<(u32, String, bool)> {
    let Ok(bytes) = m.read_memory(pc, n.saturating_mul(4)) else { return Vec::new() };
    let (mut out, mut off) = (Vec::new(), 0usize);
    while out.len() < n {
        let Some(rest) = bytes.get(off..) else { break };
        let Ok((insn, len)) = decode(Addr::new(pc.wrapping_add(off as u32)), rest) else { break };
        let branch = matches!(insn, Insn::Branch(_));
        out.push((pc.wrapping_add(off as u32), insn.to_string(), branch));
        off += len.max(1);
        if branch {
            break;
        }
    }
    out
}

/// The call whose return address is `ret`, if the instruction just before it is one (a jump that writes r9): its address.
fn call_before(m: &Machine, ret: u32) -> Option<u32> {
    (2..=4u32).find_map(|len| {
        let at = ret.checked_sub(len)?;
        let bytes = m.read_memory(at, 4).ok()?;
        let (insn, l) = decode(Addr::new(at), &bytes).ok()?;
        (l == len as usize && matches!(insn, Insn::Branch(_)) && reg_use(&insn).writes.contains(&9)).then_some(at)
    })
}

fn registers(m: &Machine, out: &mut String) {
    let c = &m.cpu;
    let _ = writeln!(out, "pc (start of the block that stopped): {:#010x}   icount {}", c.pc, c.icount);
    for (i, row) in c.r.chunks(4).enumerate() {
        let cells: Vec<String> = row.iter().enumerate().map(|(j, v)| format!("r{:<2} {v:#010x}", i * 4 + j)).collect();
        let _ = writeln!(out, "  {}", cells.join("  "));
    }
    let _ = writeln!(out, "  flags {:?}   phase {}   interrupts {}", c.f, m.phase().name(), m.interrupts());
}

fn stack(m: &Machine, out: &mut String) {
    let (sp, lr) = (m.cpu.r[1], m.cpu.r[9]);
    let _ = writeln!(out, "call stack (best effort: return addresses found by their call instruction)");
    match call_before(m, lr) {
        Some(c) => {
            let _ = writeln!(out, "  r9 link {lr:#010x}: call at {c:#010x}");
        }
        None => {
            let _ = writeln!(out, "  r9 link {lr:#010x}: no call before it");
        }
    }
    let Ok(words) = m.read_memory(sp, 4 * STACK_WORDS as usize) else {
        let _ = writeln!(out, "  stack at r1 {sp:#010x} not readable");
        return;
    };
    let found = words.as_chunks::<4>().0.iter().enumerate().filter_map(|(i, w)| {
        let v = u32::from_le_bytes(*w);
        call_before(m, v).map(|c| (i as u32 * 4, v, c))
    });
    let mut n = 0;
    for (off, v, c) in found.take(FRAMES) {
        let _ = writeln!(out, "  [r1+{off:#05x}] {v:#010x}: call at {c:#010x}");
        n += 1;
    }
    if n == 0 {
        let _ = writeln!(out, "  none found in {STACK_WORDS} words above r1 {sp:#010x}");
    }
}

fn blocks(m: &Machine, out: &mut String) {
    let all = m.recorded_blocks();
    if all.is_empty() {
        let _ = writeln!(out, "last instructions: the flight recorder was off");
        return;
    }
    let first = all.len().saturating_sub(BLOCKS);
    let _ = writeln!(
        out,
        "last instructions, oldest first ({} blocks recorded, the newest {} shown; a block runs straight on to its first jump)",
        all.len(),
        all.len() - first
    );
    let mut budget = INSNS;
    let rows: Vec<Vec<(u32, String, bool)>> = all
        .iter()
        .enumerate()
        .skip(first)
        .rev()
        .map(|(i, (pc, ic))| {
            let n = all.get(i + 1).map_or(64, |next| next.1.saturating_sub(*ic).clamp(1, 64) as usize);
            let rows = disasm(m, *pc, n.min(budget));
            budget -= rows.len();
            rows
        })
        .collect();
    for (b, rows) in all.iter().skip(first).zip(rows.iter().rev()) {
        let _ = writeln!(out, "  block {:#010x} (icount {})", b.0, b.1);
        for (a, t, _) in rows {
            let _ = writeln!(out, "    {a:#010x}  {t}");
        }
    }
}

/// The text for a halt (or the hotkey): `why`, the board and image, registers, call stack and instructions.
#[must_use]
pub fn build(m: &Machine, why: &str, image: &[u8; 32]) -> String {
    let mut out = String::new();
    let _ = writeln!(out, "reason: {why}");
    let _ = writeln!(out, "board: {}", m.board().id);
    let _ = writeln!(out, "image sha256: {}", statefile::hex(image));
    let _ = writeln!(out, "build id: {}", statefile::hex(&statefile::build_id()));
    registers(m, &mut out);
    stack(m, &mut out);
    for frame in m.exception_frames() {
        out.push_str(&frame.text());
    }
    blocks(m, &mut out);
    out
}
