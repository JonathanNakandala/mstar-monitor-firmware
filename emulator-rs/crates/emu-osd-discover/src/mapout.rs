//! The candidate map: the `emu.osd.map/1` document of `emu-osd` (so `OsdMap::parse` reads it) plus a `grades` object with the
//! grade and the evidence of every field, and `status` "candidate". Fields that are unknown are left out of the document, so
//! `OsdMap::parse` names the first missing one.

use crate::{Found, Grade};
use serde_json::{Value, json};

/// Every field of a map as found.
#[derive(Clone, Debug)]
pub struct Candidate {
    /// Board id.
    pub board: String,
    /// Draw primitive entry.
    pub draw_pc: Found<u32>,
    /// Kind register.
    pub kind_reg: Found<usize>,
    /// Record register.
    pub record_reg: Found<usize>,
    /// Device context register.
    pub dc_reg: Found<usize>,
    /// Rectangle register.
    pub rect_reg: Found<usize>,
    /// Record bytes the hook reads.
    pub record_bytes: Found<usize>,
    /// `ShowWindow` entry.
    pub show_pc: Found<u32>,
    /// Window id register.
    pub hwnd_reg: Found<usize>,
    /// Show flag register.
    pub on_reg: Found<usize>,
    /// UI state byte.
    pub ui_state: Found<u32>,
    /// Canvas width and height.
    pub canvas: Found<(u32, u32)>,
}

impl Candidate {
    /// A candidate with every field unknown for the same reason.
    #[must_use]
    pub fn unknown(board: &str, why: &str) -> Self {
        fn u<T>(why: &str) -> Found<T> {
            Found::unknown(why)
        }
        Self {
            board: board.to_owned(),
            draw_pc: u(why),
            kind_reg: u(why),
            record_reg: u(why),
            dc_reg: u(why),
            rect_reg: u(why),
            record_bytes: u(why),
            show_pc: u(why),
            hwnd_reg: u(why),
            on_reg: u(why),
            ui_state: u(why),
            canvas: u(why),
        }
    }

    /// True if `OsdMap::parse` can read the document (the hooks can be installed).
    #[must_use]
    pub fn complete(&self) -> bool {
        [
            self.draw_pc.value.is_some(),
            self.show_pc.value.is_some(),
            self.canvas.value.is_some(),
            self.record_bytes.value.is_some(),
        ]
        .iter()
        .all(|b| *b)
            && [&self.kind_reg, &self.record_reg, &self.dc_reg, &self.rect_reg, &self.hwnd_reg, &self.on_reg]
                .iter()
                .all(|f| f.value.is_some())
    }

    /// The fields as `(name, grade, evidence, value text)`.
    #[must_use]
    pub fn rows(&self) -> Vec<(&'static str, Grade, &str, String)> {
        fn row<'a, T>(
            n: &'static str,
            f: &'a Found<T>,
            show: impl Fn(&T) -> String,
        ) -> (&'static str, Grade, &'a str, String) {
            (n, f.grade, f.evidence.as_str(), f.value.as_ref().map_or_else(|| "unknown".to_owned(), show))
        }
        let hex = |v: &u32| format!("{v:#x}");
        let reg = |v: &usize| format!("r{v}");
        vec![
            row("draw.pc", &self.draw_pc, hex),
            row("draw.kind_reg", &self.kind_reg, reg),
            row("draw.record_reg", &self.record_reg, reg),
            row("draw.dc_reg", &self.dc_reg, reg),
            row("draw.rect_reg", &self.rect_reg, reg),
            row("draw.record_bytes", &self.record_bytes, ToString::to_string),
            row("show.pc", &self.show_pc, hex),
            row("show.hwnd_reg", &self.hwnd_reg, reg),
            row("show.on_reg", &self.on_reg, reg),
            row("state.ui_state", &self.ui_state, hex),
            row("canvas", &self.canvas, |c| format!("{}x{}", c.0, c.1)),
        ]
    }

    /// The document.
    #[must_use]
    pub fn to_json(&self) -> Value {
        let mut draw = serde_json::Map::new();
        let mut show = serde_json::Map::new();
        let mut state = serde_json::Map::new();
        let mut canvas = serde_json::Map::new();
        let hex = |v: u32| json!(format!("{v:#x}"));
        let put = |m: &mut serde_json::Map<String, Value>, k: &str, v: Option<Value>| {
            if let Some(v) = v {
                m.insert(k.to_owned(), v);
            }
        };
        put(&mut draw, "pc", self.draw_pc.value.map(hex));
        put(&mut draw, "kind_reg", self.kind_reg.value.map(|v| json!(v)));
        put(&mut draw, "record_reg", self.record_reg.value.map(|v| json!(v)));
        put(&mut draw, "dc_reg", self.dc_reg.value.map(|v| json!(v)));
        put(&mut draw, "rect_reg", self.rect_reg.value.map(|v| json!(v)));
        put(&mut draw, "record_bytes", self.record_bytes.value.map(|v| json!(v)));
        put(&mut show, "pc", self.show_pc.value.map(hex));
        put(&mut show, "hwnd_reg", self.hwnd_reg.value.map(|v| json!(v)));
        put(&mut show, "on_reg", self.on_reg.value.map(|v| json!(v)));
        put(&mut state, "ui_state", self.ui_state.value.map(hex));
        put(&mut canvas, "width", self.canvas.value.map(|c| json!(c.0)));
        put(&mut canvas, "height", self.canvas.value.map(|c| json!(c.1)));
        let grades: serde_json::Map<String, Value> = self
            .rows()
            .into_iter()
            .map(|(n, g, e, _)| (n.to_owned(), json!({ "grade": g.letter(), "evidence": e })))
            .collect();
        json!({
            "schema": "emu.osd.map/1",
            "board": self.board,
            "status": "candidate",
            "notes": "Proposal from emu-osd-discover. Not accepted: every field has a grade in `grades` (C confirmed by a run, I inferred, U unknown). Do not move into emu-osd/data without a review.",
            "draw": draw, "show": show, "state": state, "canvas": canvas, "grades": grades,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn full() -> Candidate {
        fn c<T>(v: T) -> Found<T> {
            Found::new(v, Grade::C, "run")
        }
        Candidate {
            board: "x".into(),
            draw_pc: c(0x29_5da8),
            kind_reg: c(3),
            record_reg: c(4),
            dc_reg: c(5),
            rect_reg: c(6),
            record_bytes: Found::new(24, Grade::I, "dell"),
            show_pc: c(0x29_8a93),
            hwnd_reg: c(3),
            on_reg: c(4),
            ui_state: Found::new(0x46_e088, Grade::I, "walk"),
            canvas: Found::new((3840, 2160), Grade::I, "extents"),
        }
    }

    #[test]
    fn a_full_candidate_parses_as_a_map_and_keeps_its_grades() {
        let c = full();
        assert!(c.complete());
        let v = c.to_json();
        let m = emu_osd::OsdMap::parse(&v.to_string()).unwrap();
        assert_eq!(
            (m.draw, m.show, m.ui_state, m.canvas, m.draw_regs),
            (0x29_5da8, 0x29_8a93, Some(0x46_e088), (3840, 2160), [3, 4, 5, 6])
        );
        assert_eq!(v["grades"]["state.ui_state"]["grade"], "I");
        assert_eq!(v["status"], "candidate");
    }

    #[test]
    fn an_unknown_field_is_left_out_and_named_by_the_parser() {
        let mut c = full();
        c.draw_pc = Found::unknown("no candidate ran");
        assert!(!c.complete());
        assert!(emu_osd::OsdMap::parse(&c.to_json().to_string()).unwrap_err().contains("draw.pc"));
        assert_eq!(Candidate::unknown("x", "why").rows().iter().filter(|r| r.1 == Grade::U).count(), 11);
    }
}
