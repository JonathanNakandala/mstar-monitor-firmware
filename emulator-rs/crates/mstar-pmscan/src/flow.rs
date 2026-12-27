//! `pmbank.reachable`: the 8051 flow decode. The length and conditional-branch tables come from Python.

/// Per-opcode facts.
#[derive(Clone, Copy, Debug)]
pub struct Opcodes<'a> {
    /// Instruction length of each opcode.
    pub lengths: &'a [u8; 256],
    /// Non-zero for a conditional branch (relative offset in the last byte).
    pub cond: &'a [u8; 256],
}

/// Where the flow goes after an instruction.
enum Flow {
    Next(Option<u16>),
    Stop(Option<u16>),
}

/// The instruction at `pc` as `(length, flow)`; `None` for the reserved opcode or a truncated instruction.
fn step(code: &[u8], pc: usize, ops: Opcodes<'_>) -> Option<(usize, Flow)> {
    let &op = code.get(pc)?;
    let ln = usize::from(*ops.lengths.get(usize::from(op))?);
    if op == 0xA5 {
        return None;
    }
    let ins = code.get(pc..pc.checked_add(ln)?)?;
    let second = ins.get(1).copied().unwrap_or(0);
    let third = ins.get(2).copied().unwrap_or(0);
    let cond = ops.cond.get(usize::from(op)).copied().unwrap_or(0) != 0;
    let absolute = u16::from_be_bytes([second, third]);
    let flow = if cond || op == 0x80 {
        let rel = *ins.last()? as i8;
        let target = (pc + ln).wrapping_add_signed(isize::from(rel)) as u16;
        if op == 0x80 { Flow::Stop(Some(target)) } else { Flow::Next(Some(target)) }
    } else if op == 0x02 {
        Flow::Stop(Some(absolute))
    } else if op == 0x12 {
        Flow::Next(Some(absolute))
    } else if matches!(op & 0x1F, 0x01 | 0x11) {
        let target = (((pc + 2) & 0xF800) | (usize::from(op >> 5) << 8) | usize::from(second)) as u16;
        if op & 0x10 == 0 { Flow::Stop(Some(target)) } else { Flow::Next(Some(target)) }
    } else if matches!(op, 0x22 | 0x32 | 0x73) {
        Flow::Stop(None)
    } else {
        Flow::Next(None)
    };
    Some((ln, flow))
}

/// Marked bytes (length `limit`) and instruction starts of everything reachable from `seeds`.
/// A path ends at a blocked byte, an undecodable instruction, a stop or a visited start; `max_steps` bounds the work.
#[must_use]
pub fn reachable(
    code: &[u8],
    seeds: &[usize],
    blocked: &[u8],
    limit: usize,
    max_steps: usize,
    ops: Opcodes<'_>,
) -> (Vec<u8>, Vec<usize>) {
    let mut mark = vec![0u8; limit];
    let mut seen = vec![false; limit];
    let mut starts = Vec::new();
    let mut work: Vec<usize> = seeds.iter().copied().filter(|&s| s < limit).collect();
    let mut steps = 0;
    while steps < max_steps {
        let Some(mut pc) = work.pop() else { break };
        while steps < max_steps && seen.get(pc) == Some(&false) {
            steps += 1;
            let Some((ln, flow)) = step(code, pc, ops) else {
                break;
            };
            let end = pc + ln;
            let inside = blocked.len().min(end);
            if end > limit || blocked.get(pc..inside).is_some_and(|b| b.iter().any(|&x| x != 0)) {
                break;
            }
            if let Some(s) = seen.get_mut(pc) {
                *s = true;
            }
            starts.push(pc);
            if let Some(m) = mark.get_mut(pc..end) {
                m.fill(1);
            }
            let (target, stop) = match flow {
                Flow::Next(t) => (t, false),
                Flow::Stop(t) => (t, true),
            };
            work.extend(target.map(usize::from).filter(|&t| t < limit));
            if stop {
                break;
            }
            pc = end;
        }
    }
    (mark, starts)
}
