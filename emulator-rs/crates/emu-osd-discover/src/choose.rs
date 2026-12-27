//! Choosing the map fields from the candidates: from the probe's results (a walk ran) or from the static ranking alone (the
//! board cannot be walked). The rules are pure functions of their inputs, so they are tested without a machine.

use crate::feature::Cand;
use crate::mapout::Candidate;
use crate::probe::Stat;
use crate::roles::{DrawRoles, ShowRoles, plausible_rect};
use crate::uistate::UiCand;
use crate::walk::Phase;
use crate::{Found, Grade};
use std::collections::{BTreeMap, BTreeSet};

/// A draw candidate after the walk.
#[derive(Clone, Debug)]
pub struct Probed {
    /// The static candidate.
    pub cand: Cand,
    /// Calls during the walk.
    pub calls: u64,
    /// What the samples say (needs at least four calls).
    pub roles: Option<DrawRoles>,
    /// Calls per phase.
    pub by_phase: BTreeMap<u32, u64>,
}

/// A `ShowWindow` candidate after the walk.
#[derive(Clone, Debug)]
pub struct ProbedShow {
    /// The static candidate.
    pub cand: Cand,
    /// Calls during the walk.
    pub calls: u64,
    /// What the samples say.
    pub roles: Option<ShowRoles>,
}

const SIZES: [(u32, u32); 6] = [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440), (3840, 2160), (5120, 2880)];

/// The largest `(x + w, y + h)` of the plausible rectangles behind argument register `reg`.
pub(crate) fn extents(s: &Stat, reg: usize) -> Option<(i32, i32)> {
    let k = reg.checked_sub(3)?;
    s.samples
        .iter()
        .filter_map(|x| x.mem.get(k)?.as_deref())
        .filter_map(|b| {
            let h = |i: usize| b.get(2 * i..2 * i + 2).map(|p| i32::from(i16::from_le_bytes([p[0], p[1]])));
            Some([h(0)?, h(1)?, h(2)?, h(3)?])
        })
        .filter(|r| plausible_rect(*r))
        .map(|r| (r[0] + r[2], r[1] + r[3]))
        .reduce(|a, b| (a.0.max(b.0), a.1.max(b.1)))
}

/// A one-line guess at a record layout from the first bytes of the records of one kind.
#[must_use]
pub fn layout_hint(recs: &[&[u8]]) -> String {
    let w0: Vec<u32> =
        recs.iter().filter_map(|r| r.get(..4)).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect();
    let n = w0.len().max(1);
    let argb = w0.iter().filter(|w| **w >> 24 == 0xff || **w >> 24 == 0).count() * 10 >= n * 9
        && w0.iter().any(|w| *w > 0xffff);
    let idx = w0.iter().filter(|w| **w < 0x400).count() * 10 >= n * 9;
    let ptr4 = recs
        .iter()
        .filter_map(|r| r.get(4..8))
        .filter(|b| (0x1000..0xa000_0000).contains(&u32::from_le_bytes([b[0], b[1], b[2], b[3]])))
        .count()
        * 10
        >= n * 9;
    let mut h = Vec::new();
    if argb {
        h.push("u32 at 0 looks like a colour (alpha 0x00 or 0xff)");
    }
    if idx {
        h.push("word at 0 is a small index");
    }
    if ptr4 {
        h.push("word at 4 points into memory");
    }
    if h.is_empty() { "no pattern recognised".to_owned() } else { h.join("; ") }
}

/// Picks the draw primitive, `ShowWindow` and the UI byte from the probe's results and grades each.
#[must_use]
pub fn choose(
    board: &str,
    draw: &[Probed],
    show: &[ProbedShow],
    ui: &[UiCand],
    phases: &[Phase],
    stats: &BTreeMap<u32, Stat>,
) -> Candidate {
    let mut c = Candidate::unknown(board, "no candidate behaved like it in the key walk");
    let key = |a: &Probed| a.roles.as_ref().map(|r| (r.score, a.cand.score));
    let mut ranked: Vec<&Probed> = draw.iter().filter(|p| p.roles.as_ref().is_some_and(|r| r.score >= 8)).collect();
    ranked.sort_by_key(|p| std::cmp::Reverse(key(p)));
    let mut draw_phases = BTreeSet::new();
    if let (Some(top), Some(r)) = (ranked.first(), ranked.first().and_then(|p| p.roles.as_ref())) {
        let ties = ranked.iter().filter(|p| key(p) == key(top)).count();
        let g = if r.score >= 11 && ties == 1 { Grade::C } else { Grade::I };
        let ev = format!(
            "probe: {} calls, {} in key phases and {} idle, dynamic score {}/13, static score {}; {} tied; the instructions {} the probe on kind and rectangle",
            top.calls,
            r.key_calls,
            r.idle_calls,
            r.score,
            top.cand.score,
            ties,
            if top.cand.args.kind == r.kind_reg && top.cand.args.rect == r.rect_reg {
                "agree with"
            } else {
                "do not say the same as"
            }
        );
        c.draw_pc = Found::new(top.cand.pc, g, ev);
        draw_phases = top.by_phase.keys().filter_map(|p| phases.get(*p as usize)).map(|p| p.label.clone()).collect();
        let reg = |v: Option<usize>, what: &str| {
            v.map_or_else(
                || Found::unknown(format!("{what}: no argument fits")),
                |v| Found::new(v, g, format!("{what} from the samples of {:#x}", top.cand.pc)),
            )
        };
        c.kind_reg = reg(r.kind_reg, "kind (small integers, several values)");
        c.record_reg = reg(r.record_reg, "record (pointer, varying content)");
        c.rect_reg = reg(r.rect_reg, "rectangle (plausible x, y, w, h half words)");
        if let (None, Some(k)) = (r.rect_reg, top.cand.args.rect) {
            let why = "from the instructions only (read as four half words); the values seen are not screen rectangles";
            c.rect_reg = Found::new(k, Grade::I, why);
        }
        c.dc_reg = r.dc_reg.map_or_else(
            || Found::unknown("no register left"),
            |v| Found::new(v, Grade::I, "the argument left over; its role is not observed"),
        );
        c.record_bytes = Found::new(
            24,
            Grade::I,
            "the Dell value; the hook only reads, over-reading is harmless; the real size is not observed",
        );
        if let (Some(s), Some(rr)) = (stats.get(&top.cand.pc), r.rect_reg)
            && let Some((w, h)) = extents(s, rr)
        {
            let size = SIZES.iter().find(|(sw, sh)| *sw as i32 >= w && *sh as i32 >= h);
            c.canvas = size.map_or_else(
                || Found::unknown(format!("largest rectangle ends at {w}x{h}, beyond the standard planes")),
                |s| {
                    let why = format!("smallest standard plane holding the largest rectangle drawn ({w}x{h}); the plane itself is not observed");
                    Found::new(*s, Grade::I, why)
                },
            );
        }
    }
    let mut sr: Vec<&ProbedShow> = show.iter().filter(|p| p.roles.as_ref().is_some_and(|r| r.score >= 6)).collect();
    sr.sort_by_key(|p| std::cmp::Reverse((p.roles.as_ref().map(|r| r.score), p.cand.score)));
    if let (Some(top), Some(r)) = (sr.first(), sr.first().and_then(|p| p.roles.as_ref())) {
        let ties = sr
            .iter()
            .filter(|p| p.roles.as_ref().map(|x| x.score) == Some(r.score) && p.cand.score == top.cand.score)
            .count();
        let g = if r.score >= 9 && ties == 1 { Grade::C } else { Grade::I };
        c.show_pc = Found::new(
            top.cand.pc,
            g,
            format!(
                "probe: {} calls, {} window ids, dynamic score {}/9, static {}; {} tied",
                top.calls, r.windows, r.score, top.cand.score, ties
            ),
        );
        let reg = |v: Option<usize>, what: &str| {
            v.map_or_else(|| Found::unknown(format!("{what}: no argument fits")), |v| Found::new(v, g, what.to_owned()))
        };
        c.hwnd_reg = reg(r.hwnd_reg, "window id (several values up to 0xffff)");
        c.on_reg = reg(r.on_reg, "show flag (only 0 and 1)");
    }
    if let Some(u) = ui.first() {
        let lead = ui.get(1).is_none_or(|n| u.score >= n.score + 10);
        let overlap = u.phases.iter().filter(|p| draw_phases.contains(*p)).count() * 2 >= u.phases.len();
        let g = if u.reverts && u.phases.len() >= 3 && lead && overlap && c.draw_pc.grade == Grade::C {
            Grade::C
        } else {
            Grade::I
        };
        c.ui_state = Found::new(
            u.addr,
            g,
            format!(
                "changes in {} key phases, values {:x?}, {} code references, score {} (next best {})",
                u.phases.len(),
                u.values.iter().take(8).collect::<Vec<_>>(),
                u.xrefs,
                u.score,
                ui.get(1).map_or(0, |n| n.score)
            ),
        );
    } else {
        c.ui_state = Found::unknown("no byte changed with keys and stayed stable while idle");
    }
    c
}

/// The map of a board that cannot be walked: only what the instruction patterns say, every field [I] or unknown. A candidate is
/// taken only when it matches the Dell shape almost fully (score 12 or more of 14) and stands at least two points above the
/// next one; `ShowWindow` needs 11 of 12 and a strict lead.
#[must_use]
pub fn choose_static(board: &str, draw: &[Cand], show: &[Cand], why: &str) -> Candidate {
    let mut c = Candidate::unknown(board, why);
    if let Some(t) = draw.first().filter(|t| t.score >= 12 && draw.get(1).is_none_or(|n| n.score + 2 <= t.score)) {
        let ev = format!(
            "static only, never run ({why}): score {} of 14, next best {}; {}",
            t.score,
            draw.get(1).map_or(0, |n| n.score),
            t.why.join("; ")
        );
        c.draw_pc = Found::new(t.pc, Grade::I, ev);
        let reg = |v: Option<usize>, what: &str| {
            v.map_or_else(
                || Found::unknown(format!("{what}: the code does not say")),
                |v| Found::new(v, Grade::I, format!("{what}, from the argument copies of the prologue (static)")),
            )
        };
        c.kind_reg = reg(t.args.kind, "kind (the switch operand)");
        c.rect_reg = reg(t.args.rect, "rectangle (read as four half words)");
        c.record_reg = reg(t.args.record, "record (handed on unread)");
        c.dc_reg = reg(t.args.dc, "context (read before the dispatch)");
    }
    if let Some(t) = show.first().filter(|t| t.score >= 11 && show.get(1).is_none_or(|n| n.score < t.score)) {
        c.show_pc = Found::new(
            t.pc,
            Grade::I,
            format!(
                "static only, never run: score {} of 12, next best {}",
                t.score,
                show.get(1).map_or(0, |n| n.score)
            ),
        );
    }
    c
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::argflow::ArgRoles;

    fn cand(pc: u32, score: u32) -> Cand {
        let args = ArgRoles { kind: Some(3), rect: Some(6), record: Some(4), dc: Some(5), loads: [0; 4] };
        Cand { pc, score, bytes: 200, callers: 1, why: vec![], args }
    }

    #[test]
    fn a_clear_static_lead_is_taken_as_inferred() {
        let c = choose_static("x", &[cand(0x100, 13), cand(0x200, 10)], &[cand(0x300, 12), cand(0x400, 9)], "no walk");
        assert_eq!((c.draw_pc.value, c.draw_pc.grade, c.rect_reg.value), (Some(0x100), Grade::I, Some(6)));
        assert_eq!(c.show_pc.value, Some(0x300));
        assert_eq!(c.hwnd_reg.value, None);
    }

    #[test]
    fn a_rectangle_the_samples_do_not_show_falls_back_to_the_instructions_as_inferred() {
        let roles = DrawRoles {
            kind_reg: Some(5),
            rect_reg: None,
            record_reg: Some(3),
            dc_reg: Some(4),
            rect_ok: 0.0,
            rects: 0,
            frac: [0.0; 4],
            distinct: [(0, 0); 4],
            kinds: vec![],
            score: 9,
            key_calls: 20,
            idle_calls: 0,
        };
        let p = Probed { cand: cand(0x500, 10), calls: 20, roles: Some(roles), by_phase: BTreeMap::new() };
        let c = choose("x", &[p], &[], &[], &[], &BTreeMap::new());
        assert_eq!((c.draw_pc.grade, c.rect_reg.value, c.rect_reg.grade), (Grade::I, Some(6), Grade::I));
        assert_eq!(c.canvas.value, None);
        assert!(!c.complete());
    }

    #[test]
    fn a_close_second_or_a_weak_first_stays_unknown() {
        assert_eq!(choose_static("x", &[cand(1, 13), cand(2, 12)], &[], "w").draw_pc.value, None);
        assert_eq!(choose_static("x", &[cand(1, 11)], &[cand(2, 12), cand(3, 12)], "w").draw_pc.value, None);
        assert_eq!(choose_static("x", &[], &[cand(2, 12), cand(3, 12)], "w").show_pc.value, None);
    }
}
