//! Classes and the proposed row for each: poll-wait (which bit, which polarity, a ready model), identity compare (the
//! firmware's own constant), everything else a conservative default marked for review.

use crate::model::{Class, Model, Proposal, UnknownRead};
use crate::testexpr::{Test, Use, holds};
use emu_aeon_decode::Cond;

/// Reads at one pc, with no other progress, beyond which a read counts as a poll even without a loop in the code.
pub(crate) const POLL_REPEATS: u64 = 8;

/// The class of a read.
#[must_use]
pub fn class_of(r: &UnknownRead) -> Class {
    if r.in_isr {
        return Class::IsrStatus;
    }
    let u = &r.usage;
    let looped = u.branch.is_some_and(|b| b.back_edge || b.fall_back_jump.is_some());
    if looped || r.count_at_pc >= POLL_REPEATS {
        return Class::PollWait;
    }
    if u.tests.is_empty() {
        return if u.stored || u.used { Class::Data } else { Class::Unknown };
    }
    let whole = |t: &Test| t.shift == 0 && t.mask == width_mask(r.width) && matches!(t.cond, Cond::Eq | Cond::Ne);
    if u.branch.is_some() && u.tests.iter().any(|t| whole(t) && t.imm != 0) {
        Class::IdentityCompare
    } else {
        Class::StatusTest
    }
}

fn width_mask(w: u8) -> u32 {
    if w >= 4 { u32::MAX } else { (1u32 << (8 * u32::from(w))) - 1 }
}

fn lowbit(m: u32) -> u32 {
    m.isolate_lowest_one()
}

/// The value that makes `holds(test, v) == want`, trying the likely ones first.
fn value_for(t: &Test, want: bool) -> Option<u32> {
    let target = (t.imm as u32) << t.shift;
    let high = if t.mask == 0 { 0 } else { 1 << (31 - t.mask.leading_zeros()) };
    let cands =
        [0, lowbit(t.mask), high, target, t.mask, target.wrapping_add(1 << t.shift), target.wrapping_sub(1 << t.shift)];
    cands.into_iter().map(|c| c & t.mask).find(|c| holds(t, *c) == want)
}

fn describe(t: &Test) -> String {
    let m = if t.mask == u32::MAX { String::new() } else { format!("(v & {:#x})", t.mask) };
    let m = if t.sext > 0 { format!("sext{}({})", t.sext, if m.is_empty() { "v".to_owned() } else { m }) } else { m };
    let v = if m.is_empty() { "v".to_owned() } else { m };
    let v = if t.shift > 0 { format!("({v} >> {})", t.shift) } else { v };
    format!("{v} {} {:#x}", t.cond.name(), t.imm)
}

/// The proposal for one unknown read (before the known boards are consulted).
#[must_use]
pub fn propose(r: &UnknownRead, phase: &str) -> Proposal {
    let (model, grade, review, mut evidence) = derive(r);
    if r.row_exists {
        evidence = format!("a row already exists and the latch model stalls the run here; {evidence}");
    }
    Proposal {
        id: format!("P{:04}", r.seq),
        address: r.address,
        width: r.width,
        access: if r.written { "rw" } else { "r" },
        phase: phase.to_owned(),
        class: r.class,
        model,
        grade,
        needs_review: review,
        evidence,
        borrowed: Vec::new(),
        source: "own".to_owned(),
        closed: false,
    }
}

fn derive(r: &UnknownRead) -> (Model, char, bool, String) {
    let u: &Use = &r.usage;
    let at = format!("pc {:#x}", r.pc);
    match r.class {
        Class::PollWait => match u.branch {
            Some(b) if b.back_edge || b.fall_back_jump.is_some() => {
                let want = if b.back_edge { !b.taken_when_true } else { b.taken_when_true };
                let t = b.test;
                let exit = format!("the loop at {at} exits when {} is {want}", describe(&t));
                if holds(&t, r.last_value) == want && r.stalled {
                    // The run stopped here, so the value it read did not clear the stall whatever the test says. The
                    // alternative (propose it and verify on the next run) is left to the caller; this stays ungraded.
                    return (
                        Model::Latch,
                        'U',
                        true,
                        format!(
                            "{exit}; the value the run read ({:#x}) satisfies that test but the run still stalled here after {} reads: another condition holds the loop, not derived",
                            r.last_value, r.count_at_pc
                        ),
                    );
                }
                if holds(&t, r.last_value) == want {
                    return (
                        Model::Latch,
                        'I',
                        false,
                        format!("{exit}; the value the run read ({:#x}) already leaves it", r.last_value),
                    );
                }
                if holds(&t, 0) == want && r.written {
                    let m = t.mask;
                    return (
                        Model::SelfClear(m),
                        'I',
                        false,
                        format!(
                            "{exit}; the address is also written and the latch keeps what was written, so a start bit that reads back 0: mask {m:#x}"
                        ),
                    );
                }
                match value_for(&t, want) {
                    Some(v) => (Model::Fixed(v), 'I', false, format!("{exit}; {v:#x} satisfies it")),
                    None => (Model::Latch, 'U', true, format!("{exit}; no simple value found")),
                }
            }
            _ => (
                Model::Latch,
                'U',
                true,
                format!(
                    "read {} times at {at} without progress; no loop branch recognised, polarity unknown",
                    r.count_at_pc
                ),
            ),
        },
        Class::IdentityCompare => {
            let imms: Vec<u32> = u
                .tests
                .iter()
                .filter(|t| matches!(t.cond, Cond::Eq | Cond::Ne) && t.imm != 0)
                .map(|t| t.imm as u32)
                .collect();
            let first = imms.first().copied().unwrap_or(0);
            let list: Vec<String> = imms.iter().map(|i| format!("{i:#x}")).collect();
            let single = imms.iter().all(|i| *i == first);
            let note = if single { "one immediate" } else { "several immediates, the first is proposed" };
            (
                Model::Fixed(first),
                'I',
                true,
                format!(
                    "whole value compared with {} at {at} ({note}); which side is the wanted one is not derived",
                    list.join(", ")
                ),
            )
        }
        Class::StatusTest => {
            let t: Vec<String> = u.tests.iter().map(describe).collect();
            (Model::Latch, 'U', true, format!("tested ({}) at {at} outside a loop; default 0 kept", t.join("; ")))
        }
        Class::IsrStatus => (Model::Latch, 'U', true, "read inside the tick handler; default 0 kept".to_owned()),
        Class::Data => (Model::Latch, 'U', true, format!("value used but not tested near {at}; default 0 kept")),
        Class::Unknown => (Model::Latch, 'U', true, format!("no recognisable use near {at}; default 0 kept")),
    }
}
