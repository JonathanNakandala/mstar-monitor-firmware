//! Static census over a listing: panel register constants, link training calls and GPIO pin writes.
//!
//! All three are call-site patterns, so every row says what the code passes, not what the hardware does.

use crate::listing::{Insn, imm};
use std::collections::BTreeMap;

/// One row of the static census.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Row {
    /// `timing`, `link` or `gpio`.
    pub kind: &'static str,
    /// First site (address of the first instruction of the pattern).
    pub site: u32,
    /// Number of sites with the same key.
    pub n: u32,
    /// Key fields (see the module functions).
    pub key: [String; 3],
}

impl Row {
    /// TSV line `family kind site n key1 key2 key3 tag` (tag `C`: the pattern is in the code).
    #[must_use]
    pub fn tsv(&self, family: &str) -> String {
        format!(
            "{family}\t{}\t0x{:06x}\t{}\t{}\t{}\t{}\tC",
            self.kind, self.site, self.n, self.key[0], self.key[1], self.key[2]
        )
    }
}

fn is_panel_handle(h: u32) -> bool {
    matches!(h >> 8, 0x111a..=0x111f | 0x112e | 0x112f | 0x1130..=0x113f | 0x172c | 0x172d)
}

/// The constant loaded into `reg` by one of the next `window` instructions before a `jal`, and that `jal`'s target.
fn const_then_call(code: &[Insn], from: usize, reg: &str, window: usize) -> Option<(i64, Option<u32>)> {
    let mut value = None;
    for i in code.get(from..)?.iter().take(window) {
        if let Some((r, k)) = i.const_load()
            && r == reg
        {
            value = Some(k);
        }
        if let Some(t) = i.jal_target() {
            return value.map(|v| (v, Some(t)));
        }
    }
    None
}

/// Halfword constants written to panel handles: `movhi rX,0x11; ori rX,rX,0x3008; ...; ori r4,r0,K; jal W`.
/// Key: handle, value, writer function.
#[must_use]
pub fn timing_writes(code: &[Insn]) -> Vec<Row> {
    let mut rows = Vec::new();
    for (i, w) in code.windows(2).enumerate() {
        let (Some(hi), Some(lo)) = (w.first(), w.get(1)) else { continue };
        if hi.op != "movhi" || lo.op != "ori" || lo.arg(0) != hi.arg(0) || lo.arg(1) != hi.arg(0) {
            continue;
        }
        let (Some(h), Some(l)) = (hi.arg(1).and_then(imm), lo.arg(2).and_then(imm)) else { continue };
        let handle = (h as u32) << 16 | l as u32;
        if !is_panel_handle(handle) {
            continue;
        }
        if let Some((v, t)) = const_then_call(code, i + 2, "r4", 6) {
            let callee = t.map_or_else(|| "-".to_string(), |t| format!("0x{t:06x}"));
            rows.push(Row {
                kind: "timing",
                site: hi.addr,
                n: 1,
                key: [format!("0x{handle:06x}"), v.to_string(), callee],
            });
        }
    }
    rows
}

/// Calls that pass a DP link rate code and a lane count to a function that writes DPCD 0x100 and 0x101 within
/// 0x700 bytes of its start. Key: callee, rate code, lanes; one row per key with the number of sites. Each callee
/// also gets a `link_dpcd107` row naming the constants it writes to DPCD 0x107.
#[must_use]
pub fn link_calls(code: &[Insn]) -> Vec<Row> {
    let mut by_key: BTreeMap<(u32, i64, i64), (u32, u32)> = BTreeMap::new();
    for (i, ins) in code.iter().enumerate() {
        let Some((reg, rate)) = ins.const_load() else { continue };
        if reg != "r4" || !matches!(rate, 0x06 | 0x0a | 0x14 | 0x1e) {
            continue;
        }
        let Some((lanes, Some(target))) = const_then_call(code, i + 1, "r5", 3) else { continue };
        if !matches!(lanes, 1 | 2 | 4) || !writes_dpcd_link(code, target) {
            continue;
        }
        let e = by_key.entry((target, rate, lanes)).or_insert((ins.addr, 0));
        e.1 += 1;
    }
    let mut rows: Vec<Row> = by_key
        .iter()
        .map(|(&(t, rate, lanes), &(site, n))| Row {
            kind: "link",
            site,
            n,
            key: [format!("0x{t:06x}"), format!("0x{rate:02x}"), lanes.to_string()],
        })
        .collect();
    let callees: std::collections::BTreeSet<u32> = by_key.keys().map(|k| k.0).collect();
    for t in callees {
        rows.push(Row {
            kind: "link_dpcd107",
            site: t,
            n: 1,
            key: [format!("0x{t:06x}"), dpcd107_values(code, t), "-".into()],
        });
    }
    rows
}

fn writes_dpcd_link(code: &[Insn], target: u32) -> bool {
    let Some(start) = code.iter().position(|i| i.addr == target) else { return false };
    let (mut rate, mut lanes) = (false, false);
    for i in code.iter().skip(start).take_while(|i| i.addr < target + 0x700) {
        if let Some(("r4", k)) = i.const_load() {
            rate |= k == 0x100;
            lanes |= k == 0x101;
        }
    }
    rate && lanes
}

/// The constants a link training function writes to DPCD 0x107 (down-spread / ignore-MSA control), as `0x10,0x80`,
/// or `none` when it does not write the register with a constant.
fn dpcd107_values(code: &[Insn], target: u32) -> String {
    let Some(start) = code.iter().position(|i| i.addr == target) else { return "none".into() };
    let mut vals = Vec::new();
    for (k, i) in code.iter().enumerate().skip(start).take_while(|(_, i)| i.addr < target + 0x700) {
        if let Some(("r4", 0x107)) = i.const_load()
            && let Some((v, Some(_))) = const_then_call(code, k + 1, "r5", 3)
        {
            vals.push(format!("0x{v:02x}"));
        }
    }
    if vals.is_empty() { "none".into() } else { vals.join(",") }
}

/// GPIO pin writes: `ori r3,r0,H; movi r4,V; movi|ori r5,r0,M; jal F` with H in 0x400..0x470.
/// Key: handle, value, mask; one row per key.
#[must_use]
pub fn gpio_writes(code: &[Insn]) -> Vec<Row> {
    let mut by_key: BTreeMap<(i64, i64, i64), (u32, u32)> = BTreeMap::new();
    for (i, ins) in code.iter().enumerate() {
        let Some(("r3", handle)) = ins.const_load() else { continue };
        if !(0x400..0x470).contains(&handle) {
            continue;
        }
        let (Some(set), Some(mask), Some(call)) = (code.get(i + 1), code.get(i + 2), code.get(i + 3)) else { continue };
        if let (Some(("r4", value)), Some(("r5", m)), Some(_)) =
            (set.const_load(), mask.const_load(), call.jal_target())
        {
            let e = by_key.entry((handle, value, m)).or_insert((ins.addr, 0));
            e.1 += 1;
        }
    }
    by_key
        .into_iter()
        .map(|((h, v, m), (site, n))| Row {
            kind: "gpio",
            site,
            n,
            key: [format!("0x{h:03x}"), v.to_string(), format!("0x{m:02x}")],
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::listing::parse;

    #[test]
    fn finds_timing_link_and_gpio_patterns() {
        let l = "\
100: bt.movhi    r7,0x11
102: bg.ori      r7,r7,0x3008
106: bt.add      r3,r7
108: bg.ori      r4,r0,0xfa0
10c: bg.jal      300
200: bg.ori      r4,r0,0x100
204: bg.ori      r4,r0,0x101
206: bg.ori      r4,r0,0x107
20a: bn.ori      r5,r0,0x10
20e: bg.jal      600
212: bt.jr       r9
400: bn.ori      r4,r0,0x14
404: bt.movi     r5,0x4
406: bg.jal      200
410: bg.ori      r3,r0,0x434
414: bt.movi     r4,0x1
416: bn.ori      r5,r0,0x40
41a: bg.jal      500
";
        let code = parse(l);
        let t = timing_writes(&code);
        assert_eq!(t.first().map(|r| r.key.clone()), Some(["0x113008".into(), "4000".into(), "0x000300".into()]));
        let k = link_calls(&code);
        assert_eq!(k.first().map(|r| (r.key[1].as_str(), r.key[2].as_str(), r.n)), Some(("0x14", "4", 1)));
        assert_eq!(k.get(1).map(|r| (r.kind, r.key[1].as_str())), Some(("link_dpcd107", "0x10")));
        let g = gpio_writes(&code);
        assert_eq!(g.first().map(|r| r.key.clone()), Some(["0x434".into(), "1".into(), "0x40".into()]));
        assert!(g.first().is_some_and(|r| r.tsv("x").starts_with("x\tgpio\t0x000410\t1\t0x434\t1\t0x40\tC")));
    }
}
