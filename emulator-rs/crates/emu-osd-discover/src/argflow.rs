//! Which argument is which, from the instructions alone: follow r3 to r6 through the register copies of the prologue and see
//! what each is used for before the dispatch. The kind is the one the switch compares, the rectangle the one read as four
//! half words (offsets 0, 2, 4, 6), the context the other one read up front, the record the one handed on unread.

use crate::code::Ins;
use crate::feature::{head, switch_bound};
use std::collections::BTreeSet;

/// Argument registers (3 to 6) by role; `None` when the code does not say.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ArgRoles {
    /// The primitive kind (the switch operand).
    pub kind: Option<usize>,
    /// The rectangle pointer.
    pub rect: Option<usize>,
    /// The record pointer (handed on, not read before the dispatch).
    pub record: Option<usize>,
    /// The context (read up front).
    pub dc: Option<usize>,
    /// Loads before the dispatch through each argument.
    pub loads: [u32; 4],
}

/// Follows the arguments through the first 80 instructions (up to the first jump through a register other than the return).
#[must_use]
pub fn arg_roles(b: &[Ins]) -> ArgRoles {
    let mut alias: Vec<Option<usize>> = (0..32).map(|r| (3..=6).contains(&r).then(|| r - 3)).collect();
    let mut loads = [0u32; 4];
    let mut half: [BTreeSet<i32>; 4] = Default::default();
    let mut kind = None;
    let bounded = switch_bound(b).is_some();
    for i in head(b, 80) {
        if i.op == "jr" && i.reg(0) != Some(9) {
            break;
        }
        if i.op == "mov" {
            if let (Some(d), Some(s)) = (i.reg(0), i.reg(1)) {
                alias[d] = alias[s];
            }
            continue;
        }
        if bounded && ["bgtui", "bgeui", "bltui", "bleui"].contains(&i.op.as_str()) && kind.is_none() {
            kind = i.reg(0).and_then(|r| alias[r]);
        }
        if i.op.starts_with('l')
            && let Some((off, base)) = i.mem(1)
            && let Some(k) = alias[base]
        {
            loads[k] += 1;
            if i.op == "lhz" || i.op == "lhs" {
                half[k].insert(off);
            }
        }
        let writes = !(i.op.starts_with('b') || i.op.starts_with("sf") || i.op.starts_with('j'));
        if let (true, Some(d)) = (writes, i.reg(0)) {
            alias[d] = None;
        }
    }
    let rect = (0..4).find(|&k| [0, 2, 4, 6].iter().all(|o| half[k].contains(o)) && Some(k) != kind);
    let mut rest: Vec<usize> = (0..4).filter(|&k| Some(k) != kind && Some(k) != rect).collect();
    rest.sort_by_key(|&k| (loads[k], k));
    let record = rest.first().copied();
    let dc = rest.get(1).copied();
    let reg = |k: Option<usize>| k.map(|k| k + 3);
    // Unless the switch operand is a copy of an argument the code does not tell the kind: say nothing then.
    let known = kind.is_some() && rect.is_some();
    ArgRoles {
        kind: reg(kind),
        rect: reg(rect),
        record: if known { reg(record) } else { None },
        dc: if known { reg(dc) } else { None },
        loads,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_aeon_decode::Operand::{self, Imm, Mem, Reg, Target};

    fn r(n: u8) -> Operand {
        Reg(emu_core::Reg::new(n).unwrap())
    }
    fn m(off: i32, b: u8) -> Operand {
        Mem { off, base: emu_core::Reg::new(b).unwrap() }
    }
    fn i(op: &str, ops: Vec<Operand>) -> Ins {
        Ins::new(0, op, ops)
    }

    /// The prologue of the Dell primitive: r3 to r11, r4 to r16, r5 to r10, r6 to r15; the context read, the rectangle read.
    fn dell() -> Vec<Ins> {
        let mut v = vec![i("addi", vec![r(1), r(1), Imm(-0x50)])];
        v.extend([(11, 3), (16, 4), (10, 5), (15, 6)].map(|(d, s)| i("mov", vec![r(d), r(s)])));
        v.extend([0, 2, 4, 6].map(|o| i("lhz", vec![r(3), m(o, 15)])));
        v.extend([0, 2, 1].map(|o| i("lbz", vec![r(7), m(o, 10)])));
        v.extend([
            i("bgtui", vec![r(11), Imm(9), Target(1)]),
            i("slli", vec![r(7), r(11), Imm(2)]),
            i("lwz", vec![r(7), m(0, 7)]),
            i("jr", vec![r(7)]),
        ]);
        v
    }

    #[test]
    fn the_dell_prologue_gives_the_dell_roles() {
        let a = arg_roles(&dell());
        assert_eq!((a.kind, a.record, a.dc, a.rect), (Some(3), Some(4), Some(5), Some(6)));
    }

    #[test]
    fn no_switch_means_no_kind_and_no_roles() {
        let b: Vec<Ins> = dell().into_iter().filter(|x| x.op != "jr").collect();
        let a = arg_roles(&b);
        assert_eq!((a.kind, a.record), (None, None));
    }
}
