//! The text report and the calibration against a known map.

use crate::pipeline::Outcome;
use crate::validate::Validation;
use crate::{Grade, parts};
use emu_osd::OsdMap;
use std::fmt::Write;

/// One calibration row.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Row {
    /// Field.
    pub field: &'static str,
    /// Found value (`unknown` if not found) and its grade.
    pub found: String,
    /// The known value.
    pub truth: String,
    /// True if equal.
    pub equal: bool,
    /// Grade claimed.
    pub grade: Grade,
}

/// Compares a candidate with a known map, field by field.
#[must_use]
pub fn calibrate(o: &Outcome, t: &OsdMap) -> Vec<Row> {
    let c = &o.candidate;
    let r = |n: &str| c.rows().into_iter().find(|x| x.0 == n).map(|x| (x.3, x.1));
    let hex = |v: u32| format!("{v:#x}");
    let reg = |v: usize| format!("r{v}");
    let truth: Vec<(&'static str, String)> = vec![
        ("draw.pc", hex(t.draw)),
        ("draw.kind_reg", reg(t.draw_regs[0])),
        ("draw.record_reg", reg(t.draw_regs[1])),
        ("draw.dc_reg", reg(t.draw_regs[2])),
        ("draw.rect_reg", reg(t.draw_regs[3])),
        ("draw.record_bytes", t.record_bytes.to_string()),
        ("show.pc", hex(t.show)),
        ("show.hwnd_reg", reg(t.show_regs[0])),
        ("show.on_reg", reg(t.show_regs[1])),
        ("state.ui_state", t.ui_state.map_or("none".into(), hex)),
        ("canvas", format!("{}x{}", t.canvas.0, t.canvas.1)),
    ];
    truth
        .into_iter()
        .map(|(field, truth)| {
            let (found, grade) = r(field).unwrap_or(("unknown".into(), Grade::U));
            Row { field, equal: found == truth, found, truth, grade }
        })
        .collect()
}

/// Precision (correct claims over claims, claims being the fields not graded U) and recall (correct over all fields).
#[must_use]
pub fn precision(rows: &[Row]) -> (usize, usize, usize) {
    let claimed = rows.iter().filter(|r| r.grade != Grade::U).count();
    (rows.iter().filter(|r| r.grade != Grade::U && r.equal).count(), claimed, rows.len())
}

/// The report text.
#[must_use]
pub fn text(o: &Outcome, v: Option<&Validation>, calib: Option<&[Row]>) -> String {
    let mut s = String::new();
    let _ = writeln!(
        s,
        "# OSD map discovery: {}\n\nboot: {}; code decoded: {} instructions, {} functions",
        o.board, o.note, o.size.0, o.size.1
    );
    if let Some(p) = &o.plan {
        let _ = writeln!(
            s,
            "walk plan: plug event {:?}, keys {:?}, {} ticks held, {} after",
            p.plug, p.keys, p.hold, p.gap
        );
    }
    if let Some(e) = &o.walk_error {
        let _ = writeln!(s, "walk: {e}");
    }
    let _ = writeln!(s, "\n## Candidate map (grade, value, evidence)");
    for (n, g, e, val) in o.candidate.rows() {
        let _ = writeln!(s, "- {n} [{}] {val}: {e}", g.letter());
    }
    let _ = writeln!(s, "\n## Draw candidates (static score / calls / dynamic score)");
    for p in o.draw.iter().take(12) {
        let d = p.roles.as_ref().map_or("-".into(), |r| {
            format!("{} (kind r{:?} rect r{:?} record r{:?}, {} rects, rect shares {:.2?}, {} key / {} idle calls, distinct (content, value) {:?}, kinds {:?})", r.score, r.kind_reg, r.rect_reg, r.record_reg, r.rects, r.frac, r.key_calls, r.idle_calls, r.distinct, r.kinds)
        });
        let _ = writeln!(s, "- {:#x}: {} / {} / {}  {}", p.cand.pc, p.cand.score, p.calls, d, p.cand.why.join("; "));
    }
    let _ = writeln!(s, "\n## ShowWindow candidates");
    for p in o.show.iter().take(8) {
        let d = p.roles.as_ref().map_or("-".into(), |r| r.score.to_string());
        let _ = writeln!(s, "- {:#x}: {} / {} / {}", p.cand.pc, p.cand.score, p.calls, d);
    }
    let _ = writeln!(s, "\n## UI state byte candidates");
    for u in &o.ui {
        let _ = writeln!(
            s,
            "- {:#x}: score {}, {} key phases, reverts {}, {} refs, values {:x?}",
            u.addr,
            u.score,
            u.phases.len(),
            u.reverts,
            u.xrefs,
            u.values.iter().take(8).collect::<Vec<_>>()
        );
    }
    let _ = writeln!(s, "\n## Registers written with keys and not while idle (hardware sinks)");
    let names = hw_census::banks::builtin();
    for k in &o.sinks {
        let name = hw_census::bus::bank_of(k.addr)
            .and_then(|b| hw_census::banks::lookup(&names, b).map(|n| format!("0x{b:04x} {} [{}]", n.name, n.tag)))
            .unwrap_or_else(|| "unnamed".into());
        let _ = writeln!(
            s,
            "- bank {:#x} ({name}): {} registers, {} key writes, {} key reads, first store at pc {:#x} in function {:?}",
            k.addr & !0xff,
            k.regs,
            k.key_writes,
            k.key_reads,
            k.first_pc,
            k.func.map(|f| format!("{f:#x}"))
        );
    }
    let _ = writeln!(s, "\n## Record kinds seen");
    for (k, n, h) in &o.kinds {
        let _ = writeln!(s, "- kind {k}: {n} samples: {h}");
    }
    let _ = writeln!(s, "\n## Partitions");
    match &o.parts {
        Err(e) => {
            let _ = writeln!(s, "- {e}");
        }
        Ok(p) => {
            for x in p {
                let k =
                    x.kind.value.as_ref().map_or_else(|| format!("[U] {}", x.kind.evidence), |k| format!("[I] {k:?}"));
                let _ = writeln!(s, "- {:04x} at {:#x} len {:#x} flags {:#x}: {k}", x.id, x.address, x.length, x.flags);
            }
            let _ = writeln!(
                s,
                "{}\nrenderer-ready (six fonts, 0810, 0820): {}",
                parts::summary(p),
                parts::renderer_ready(p)
            );
        }
    }
    if let Some(v) = v {
        let _ = writeln!(s, "\n## Validation\n{v:#?}");
    }
    if let Some(rows) = calib {
        let (ok, claimed, all) = precision(rows);
        let _ = writeln!(
            s,
            "\n## Calibration against the known map\nprecision {ok}/{claimed} claimed fields correct, {ok}/{all} of all fields"
        );
        for r in rows {
            let _ = writeln!(
                s,
                "- {} [{}] found {} truth {} {}",
                r.field,
                r.grade.letter(),
                r.found,
                r.truth,
                if r.equal { "OK" } else { "DIFFERS" }
            );
        }
    }
    s
}

/// The first samples of every probed function that ran, as JSON: arguments and the bytes behind each, in hex (for a human).
#[must_use]
pub fn samples_json(o: &Outcome) -> serde_json::Value {
    let hex = |b: &[u8]| {
        b.iter().fold(String::new(), |mut s, x| {
            let _ = write!(s, "{x:02x}");
            s
        })
    };
    let one = |s: &crate::probe::Sample| {
        let bytes: Vec<_> = s.mem.iter().map(|m| m.as_deref().map(hex)).collect();
        serde_json::json!({ "phase": s.phase, "args": s.args, "bytes": bytes })
    };
    let map: serde_json::Map<String, serde_json::Value> =
        o.samples.iter().map(|(pc, v)| (format!("{pc:#x}"), v.iter().map(one).collect::<Vec<_>>().into())).collect();
    map.into()
}
