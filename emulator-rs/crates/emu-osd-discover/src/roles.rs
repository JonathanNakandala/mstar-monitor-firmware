//! Register roles and plausibility from the probe's samples: which argument is the primitive kind, the rectangle, the record,
//! the device context; which is the window id and the show flag. Compared against the Dell layout (kind r3, record r4,
//! device context r5, rectangle r6; `ShowWindow` window id r3, flag r4) but decided from the data alone.

use crate::probe::Stat;
use std::collections::BTreeSet;

/// A rectangle as the OSD code passes it: x, y, width, height, signed half words.
fn rect_at(b: &[u8]) -> Option<[i32; 4]> {
    let h = |i: usize| b.get(2 * i..2 * i + 2).map(|p| i32::from(i16::from_le_bytes([p[0], p[1]])));
    Some([h(0)?, h(1)?, h(2)?, h(3)?])
}

/// Whether four half words look like a screen rectangle (positive size up to 4096, origin within a little over the screen).
#[must_use]
pub fn plausible_rect(r: [i32; 4]) -> bool {
    r[2] > 0
        && r[3] > 0
        && r[2] <= 4096
        && r[3] <= 4096
        && (-256..=4096).contains(&r[0])
        && (-256..=4096).contains(&r[1])
}

/// What the samples of one function say about a draw primitive.
#[derive(Clone, Debug, PartialEq)]
pub struct DrawRoles {
    /// Argument register holding the primitive kind.
    pub kind_reg: Option<usize>,
    /// Argument register pointing at the rectangle.
    pub rect_reg: Option<usize>,
    /// Argument register pointing at the record.
    pub record_reg: Option<usize>,
    /// The remaining argument register (the device context in the Dell).
    pub dc_reg: Option<usize>,
    /// Share of samples whose rectangle is plausible.
    pub rect_ok: f64,
    /// Distinct plausible rectangles.
    pub rects: usize,
    /// Per argument register: distinct 24-byte contents behind it, and distinct values of the register itself.
    pub distinct: [(usize, usize); 4],
    /// Per argument register (r3 to r6): share of samples whose target reads as a plausible rectangle.
    pub frac: [f64; 4],
    /// The kinds seen with their call counts.
    pub kinds: Vec<(u32, usize)>,
    /// Dynamic score (0 to 13).
    pub score: u32,
    /// Calls outside the idle phases and inside them.
    pub key_calls: u64,
    /// Calls in idle phases.
    pub idle_calls: u64,
}

fn regs() -> [usize; 4] {
    [3, 4, 5, 6]
}

/// Calls in key phases and in idle phases; `class` says which a phase is (`None`: the settle phase, not counted).
fn phase_calls(s: &Stat, class: &dyn Fn(u32) -> Option<bool>) -> (u64, u64) {
    s.by_phase.iter().fold((0, 0), |(k, i), (p, n)| match class(*p) {
        Some(true) => (k + n, i),
        Some(false) => (k, i + n),
        None => (k, i),
    })
}

/// Reads the roles of a draw primitive candidate. `key` classifies a phase: `Some(true)` a key is pressed, `Some(false)` idle
/// control, `None` settle. `pre_loads` (static) tells the context, read up front, from the record, handed on.
#[must_use]
pub fn draw_roles(s: &Stat, pre_loads: [u32; 4], key: &dyn Fn(u32) -> Option<bool>) -> Option<DrawRoles> {
    if s.samples.len() < 4 {
        return None;
    }
    let n = s.samples.len() as f64;
    let rect_of = |k: usize| -> Vec<Option<[i32; 4]>> {
        s.samples.iter().map(|x| x.mem.get(k).and_then(|m| m.as_deref()).and_then(rect_at)).collect()
    };
    // Rectangle register: the argument whose target is a plausible rectangle in nearly every call, with several distinct ones.
    let mut best: Option<(usize, f64, usize)> = None;
    let mut frac = [0.0; 4];
    for (k, r) in rect_of_all(&rect_of) {
        let ok = r.iter().flatten().filter(|x| plausible_rect(**x)).count() as f64 / n;
        frac[k] = ok;
        let d: BTreeSet<[i32; 4]> = r.iter().flatten().copied().filter(|x| plausible_rect(*x)).collect();
        if ok >= 0.75 && d.len() >= 3 && best.is_none_or(|b| d.len() > b.2) {
            best = Some((k, ok, d.len()));
        }
    }
    let rect_reg = best.map(|b| regs()[b.0]);
    // Kind register: small integers (at most 15), two to twelve distinct values.
    let kind_idx = (0..4).find(|&k| {
        let v: BTreeSet<u32> = s.samples.iter().map(|x| x.args[k]).collect();
        v.len() >= 2 && v.len() <= 12 && v.iter().all(|x| *x <= 15) && Some(regs()[k]) != rect_reg
    });
    let kind_reg = kind_idx.map(|k| regs()[k]);
    let content = |k: usize| -> (usize, usize) {
        let ptrs = s.samples.iter().filter(|x| x.mem[k].is_some()).count();
        let d: BTreeSet<&Vec<u8>> = s.samples.iter().filter_map(|x| x.mem[k].as_ref()).collect();
        (ptrs, d.len())
    };
    let mut rest: Vec<usize> = (0..4).filter(|&k| Some(regs()[k]) != rect_reg && Some(regs()[k]) != kind_reg).collect();
    rest.retain(|&k| content(k).0 as f64 / n >= 0.9);
    rest.sort_by_key(|&k| (pre_loads[k], std::cmp::Reverse(content(k).1)));
    let record_reg = rest.first().filter(|&&k| content(k).1 >= 1).map(|&k| regs()[k]);
    let dc_reg =
        (0..4).map(|k| regs()[k]).find(|r| Some(*r) != rect_reg && Some(*r) != kind_reg && Some(*r) != record_reg);
    let mut kinds: Vec<(u32, usize)> = Vec::new();
    if let Some(k) = kind_idx {
        for x in &s.samples {
            match kinds.iter_mut().find(|(v, _)| *v == x.args[k]) {
                Some(e) => e.1 += 1,
                None => kinds.push((x.args[k], 1)),
            }
        }
        kinds.sort_unstable();
    }
    let (key_calls, idle_calls) = phase_calls(s, key);
    let mut score = 0;
    score += 2 * u32::from(s.calls >= 10) + 4 * u32::from(best.is_some()) + 3 * u32::from(kind_reg.is_some());
    score += u32::from(record_reg.is_some());
    score += match (key_calls, idle_calls) {
        (k, 0) if k > 0 => 3,
        (k, i) if k > i => 1,
        _ => 0,
    };
    Some(DrawRoles {
        kind_reg,
        rect_reg,
        record_reg,
        dc_reg,
        rect_ok: best.map_or(0.0, |b| b.1),
        frac,
        distinct: std::array::from_fn(|k| {
            (content(k).1, s.samples.iter().map(|x| x.args[k]).collect::<BTreeSet<_>>().len())
        }),
        rects: best.map_or(0, |b| b.2),
        kinds,
        score,
        key_calls,
        idle_calls,
    })
}

fn rect_of_all(f: &dyn Fn(usize) -> Vec<Option<[i32; 4]>>) -> Vec<(usize, Vec<Option<[i32; 4]>>)> {
    (0..4).map(|k| (k, f(k))).collect()
}

/// What the samples of one function say about `ShowWindow`.
#[derive(Clone, Debug, PartialEq)]
pub struct ShowRoles {
    /// Argument register holding the window id.
    pub hwnd_reg: Option<usize>,
    /// Argument register holding the show flag (only 0 and 1).
    pub on_reg: Option<usize>,
    /// Distinct window ids.
    pub windows: usize,
    /// Dynamic score (0 to 9).
    pub score: u32,
    /// Calls outside the idle phases and inside them.
    pub key_calls: u64,
    /// Calls in idle phases.
    pub idle_calls: u64,
}

/// Reads the roles of a `ShowWindow` candidate.
#[must_use]
pub fn show_roles(s: &Stat, key: &dyn Fn(u32) -> Option<bool>) -> Option<ShowRoles> {
    if s.samples.len() < 3 {
        return None;
    }
    let col = |k: usize| -> BTreeSet<u32> { s.samples.iter().map(|x| x.args[k]).collect() };
    let on_idx = (0..4).find(|&k| col(k).iter().all(|v| *v <= 1) && col(k).len() == 2);
    let hw_idx = (0..4).find(|&k| Some(k) != on_idx && col(k).len() >= 3 && col(k).iter().all(|v| *v <= 0xffff));
    let (key_calls, idle_calls) = phase_calls(s, key);
    let mut score = 0;
    score += 3 * u32::from(on_idx.is_some()) + 3 * u32::from(hw_idx.is_some());
    score += match (key_calls, idle_calls) {
        (k, 0) if k > 0 => 3,
        (k, i) if k > i => 1,
        _ => 0,
    };
    Some(ShowRoles {
        hwnd_reg: hw_idx.map(|k| regs()[k]),
        on_reg: on_idx.map(|k| regs()[k]),
        windows: hw_idx.map_or(0, |k| col(k).len()),
        score,
        key_calls,
        idle_calls,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::probe::Sample;

    fn rect(x: i16, y: i16, w: i16, h: i16) -> Vec<u8> {
        let mut v: Vec<u8> = [x, y, w, h].iter().flat_map(|n| n.to_le_bytes()).collect();
        v.resize(24, 0);
        v
    }

    fn stat(n: u32) -> Stat {
        let samples = (0..n)
            .map(|i| Sample {
                phase: 1 + i % 3,
                args: [2 + i % 5, 0x5000 + 32 * i, 0x6000, 0x7000 + 8 * i],
                mem: [
                    None,
                    Some(vec![i as u8; 24]),
                    Some(vec![9; 24]),
                    Some(rect(10 * i as i16, 5, 100 + i as i16, 40)),
                ],
            })
            .collect();
        Stat { calls: u64::from(n), by_phase: [(1, u64::from(n))].into(), samples }
    }

    #[test]
    fn the_dell_layout_is_recovered_from_data() {
        let r = draw_roles(&stat(30), [0; 4], &|p| Some(p >= 1)).unwrap();
        assert_eq!((r.kind_reg, r.record_reg, r.dc_reg, r.rect_reg), (Some(3), Some(4), Some(5), Some(6)));
        assert_eq!(r.score, 13);
        assert_eq!(r.kinds.len(), 5);
    }

    #[test]
    fn an_idle_function_scores_lower() {
        let mut s = stat(30);
        s.by_phase = [(0, 30)].into();
        assert_eq!(draw_roles(&s, [0; 4], &|p| Some(p >= 1)).unwrap().score, 10);
    }

    #[test]
    fn non_rectangles_give_no_rect_register() {
        let mut s = stat(30);
        for x in &mut s.samples {
            x.mem[3] = Some(vec![0xff; 24]);
        }
        assert_eq!(draw_roles(&s, [0; 4], &|_| Some(true)).unwrap().rect_reg, None);
    }

    #[test]
    fn show_roles_find_id_and_flag() {
        let samples =
            (0..8).map(|i| Sample { phase: 2, args: [10 + i, i % 2, 0, 0], mem: [None, None, None, None] }).collect();
        let s = Stat { calls: 8, by_phase: [(2, 8)].into(), samples };
        let r = show_roles(&s, &|p| Some(p == 2)).unwrap();
        assert_eq!((r.hwnd_reg, r.on_reg, r.score), (Some(3), Some(4), 9));
    }
}
