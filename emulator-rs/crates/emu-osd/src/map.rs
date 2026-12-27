//! Where the OSD code of one image lives: the draw primitive, `ShowWindow` and the state bytes, as data with citations.
//! Not a board-profile group: a sibling profile that `extends` the Dell would inherit the addresses (docs/osd.md).

use crate::mapgop::{self, GopSpec};
use crate::res::{Containers, is_allowed};
use crate::textsrc::TextSourceSpec;
use serde_json::Value;

const DELL: &str = include_str!("../data/dell-up2718q.json");
const KTC: &str = include_str!("../../../data/osd/ktc-m27p20p.json");
const GP27U: &str = include_str!("../../../data/osd/cooler-master-gp27u.json");
const UP3218K: &str = include_str!("../../../data/osd/dell-up3218k.json");
const UP3218K_M2T102: &str = include_str!("../../../data/osd/dell-up3218k-m2t102.json");

/// The run-time addresses and register roles of one image's OSD code (`emu.osd.map/1`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OsdMap {
    /// Board id this map was written for.
    pub board: String,
    /// Entry of the draw primitive.
    pub draw: u32,
    /// Registers (r-numbers) holding kind, record pointer, device context, rectangle pointer at the draw entry.
    pub draw_regs: [usize; 4],
    /// Bytes of the record the hook reads.
    pub record_bytes: usize,
    /// Entry of `ShowWindow`.
    pub show: u32,
    /// Registers holding the window id and the show flag at the `ShowWindow` entry.
    pub show_regs: [usize; 2],
    /// Entry of `MoveWindow` and the registers holding window id, x and y there (optional section `move`).
    pub move_window: Option<(u32, [usize; 3])>,
    /// Pointer array of the per-page window position tables (optional `windows.pos_ptrs`): with the page variable it gives a
    /// window's last descendant.
    pub pos_ptrs: Option<u32>,
    /// Word holding the pointer to the current page's position records (optional `windows.pos_current`, the Samsung).
    pub pos_current: Option<u32>,
    /// Each page draws into its own plane of its root window's size, and the screen position is not modelled: the frame
    /// `plane.frame` is what a smaller plane is centred in (optional, the Samsung).
    pub plane: Option<(u32, u32)>,
    /// Entry of the firmware's dirty-rectangle copy (back buffer towards the screen) and the register holding the rectangle
    /// pointer (optional section `present`). With it the picture is what was copied, not what was drawn.
    pub present: Option<(u32, usize)>,
    /// Entry of the rectangle fill of an OSD buffer and the registers holding the buffer-id pointer, the ARGB colour and the
    /// rectangle pointer (optional `fill`). The firmware erases closed popups with it, not with the draw primitive.
    pub fill: Option<(u32, [usize; 3])>,
    /// Entry of the whole-buffer fill and the registers holding the buffer-id pointer and the colour (optional `fill_all`).
    pub fill_all: Option<(u32, [usize; 2])>,
    /// UI state values at which the OSD is closed (`state.idle_ui`, a number or a list; default [`DEFAULT_IDLE_UI`]).
    pub idle_ui: Vec<u32>,
    /// UI state byte.
    pub ui_state: Option<u32>,
    /// Page variable (a word).
    pub page_var: Option<u32>,
    /// Focus window word (a half word).
    pub focus_word: Option<u32>,
    /// Canvas width and height.
    pub canvas: (u32, u32),
    /// The bitmap and string partitions of the board (optional section `partitions`; default 0810 and 0820). Checked
    /// against the per-board allow-list at parse time.
    pub partitions: Containers,
    /// The second rule family (hardware windows); `None` for the draw-primitive family.
    pub gop: Option<GopSpec>,
    /// Where the menu text lives when it is application glyph cells (optional `text_source`).
    pub text_source: Option<TextSourceSpec>,
}

/// The closed-OSD UI state of a map that names none (the Dell UP2718Q's).
pub const DEFAULT_IDLE_UI: u32 = 0x10;

/// `state.idle_ui`: one number or a list of numbers.
fn idle_ui(v: &Value) -> Result<Vec<u32>, String> {
    let bad = || "emu.osd.map/1: state.idle_ui is not a number or a list of numbers".to_owned();
    let one = |n: &Value| n.as_u64().and_then(|n| u32::try_from(n).ok()).ok_or_else(bad);
    match v.get("state").and_then(|s| s.get("idle_ui")) {
        None => Ok(vec![DEFAULT_IDLE_UI]),
        Some(Value::Array(a)) => a.iter().map(one).collect(),
        Some(n) => Ok(vec![one(n)?]),
    }
}

fn num(v: &Value, path: &str) -> Result<u32, String> {
    let at = path.split('.').try_fold(v, |v, k| v.get(k)).ok_or_else(|| format!("emu.osd.map/1: missing {path}"))?;
    match at {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()),
        Value::String(s) => s.strip_prefix("0x").map_or_else(|| s.parse().ok(), |h| u32::from_str_radix(h, 16).ok()),
        _ => None,
    }
    .ok_or_else(|| format!("emu.osd.map/1: {path} is not a 32-bit number"))
}

/// `ShowWindow`'s entry and registers; a second-family map may give the focus call instead.
fn show(v: &Value, gop: Option<&GopSpec>) -> Result<(u32, [usize; 2]), String> {
    let reg = |p: &str| {
        num(v, p).map(|n| n as usize).and_then(|n| if n < 32 { Ok(n) } else { Err(format!("{p}: not a register")) })
    };
    match (gop.and_then(|g| g.focus), num(v, "show.pc")) {
        (Some(f), Err(_)) => Ok((f.pc, [f.index_reg, f.entry_reg])),
        _ => Ok((num(v, "show.pc")?, [reg("show.hwnd_reg")?, reg("show.on_reg")?])),
    }
}

/// The optional `plane` section: `{"width": 800, "height": 600}`.
fn plane(v: &Value) -> Option<(u32, u32)> {
    num(v, "plane.width").ok().zip(num(v, "plane.height").ok())
}

/// The optional `partitions` section: `{"bitmaps": "0811", "strings": "0821"}` (hex ids). Only a pair on the board's allow-list
/// (`res::allowed_containers`) is accepted: a map cannot make the renderer open any other partition.
fn partitions(v: &Value, board: &str) -> Result<Containers, String> {
    let Some(p) = v.get("partitions") else { return Ok(Containers::DELL) };
    let id = |k: &str| {
        p.get(k)
            .and_then(Value::as_str)
            .and_then(|s| u16::from_str_radix(s.trim_start_matches("0x"), 16).ok())
            .ok_or_else(|| format!("emu.osd.map/1: partitions.{k} is not a hex partition id"))
    };
    let c = Containers { bitmaps: id("bitmaps")?, strings: id("strings")? };
    if is_allowed(board, c) {
        Ok(c)
    } else {
        Err(format!(
            "emu.osd.map/1: partitions {:04x} and {:04x} are not on the allow-list of board {board:?}",
            c.bitmaps, c.strings
        ))
    }
}

impl OsdMap {
    /// Parses an `emu.osd.map/1` document.
    ///
    /// # Errors
    /// A text naming the missing or malformed field.
    pub fn parse(text: &str) -> Result<Self, String> {
        let v: Value = serde_json::from_str(text).map_err(|e| format!("emu.osd.map/1: {e}"))?;
        if v.get("schema").and_then(Value::as_str) != Some("emu.osd.map/1") {
            return Err("emu.osd.map/1: schema is not emu.osd.map/1".into());
        }
        let reg = |p: &str| {
            num(&v, p)
                .map(|n| n as usize)
                .and_then(|n| if n < 32 { Ok(n) } else { Err(format!("{p}: not a register")) })
        };
        let opt = |p: &str| num(&v, p).ok();
        let move_window = match num(&v, "move.pc") {
            Ok(pc) => Some((pc, [reg("move.hwnd_reg")?, reg("move.x_reg")?, reg("move.y_reg")?])),
            Err(_) => None,
        };
        let present = match num(&v, "present.pc") {
            Ok(pc) => Some((pc, reg("present.rect_reg")?)),
            Err(_) => None,
        };
        let fill = match num(&v, "fill.pc") {
            Ok(pc) => Some((pc, [reg("fill.dc_reg")?, reg("fill.colour_reg")?, reg("fill.rect_reg")?])),
            Err(_) => None,
        };
        let fill_all = match num(&v, "fill_all.pc") {
            Ok(pc) => Some((pc, [reg("fill_all.dc_reg")?, reg("fill_all.colour_reg")?])),
            Err(_) => None,
        };
        let idle_ui = idle_ui(&v)?;
        let board = v.get("board").and_then(Value::as_str).unwrap_or("").to_owned();
        let partitions = partitions(&v, &board)?;
        let gop = mapgop::parse(&v)?;
        let text_source = v.get("text_source").map(TextSourceSpec::parse).transpose()?;
        num(&v, "draw.pc")?;
        let (show_pc, show_regs) = show(&v, gop.as_ref())?;
        Ok(Self {
            gop,
            text_source,
            board,
            partitions,
            draw: num(&v, "draw.pc")?,
            draw_regs: [reg("draw.kind_reg")?, reg("draw.record_reg")?, reg("draw.dc_reg")?, reg("draw.rect_reg")?],
            record_bytes: num(&v, "draw.record_bytes")? as usize,
            show: show_pc,
            show_regs,
            move_window,
            present,
            fill,
            fill_all,
            idle_ui,
            pos_ptrs: opt("windows.pos_ptrs"),
            pos_current: opt("windows.pos_current"),
            plane: plane(&v),
            ui_state: opt("state.ui_state"),
            page_var: opt("state.page_var"),
            focus_word: opt("state.focus_word").or_else(|| gop.and_then(|g| g.focus_byte)),
            canvas: (num(&v, "canvas.width")?, num(&v, "canvas.height")?),
        })
    }

    /// The embedded map of a board, if it has one (only the Dell UP2718Q does, as a dump or as its update file).
    #[must_use]
    pub fn for_board(id: &str) -> Option<Self> {
        matches!(id, "dell-up2718q" | "dell-up2718q-update").then(|| Self::parse(DELL).ok()).flatten()
    }

    /// The embedded draw-primitive map of a UP3218K build (`dell-up3218k` is M2T204, `dell-up3218k-m2t102` is M2T102). Data
    /// maps found by structural match to the Dell's functions (grade [I], see the maps' notes); partitions 0811 and 0821.
    #[must_use]
    pub fn embedded_up3218k(id: &str) -> Option<Self> {
        let text = match id {
            "dell-up3218k" => UP3218K,
            "dell-up3218k-m2t102" => UP3218K_M2T102,
            _ => return None,
        };
        Self::parse(text).ok()
    }

    /// The embedded second-family map of a board (KTC M27P20P, Cooler Master GP27U). Kept apart from [`Self::for_board`]
    /// because the live window and the Dell hooks assume a draw primitive.
    #[must_use]
    pub fn embedded_gop(id: &str) -> Option<Self> {
        let text = match id {
            "ktc-m27p20p" => KTC,
            "cooler-master-gp27u" => GP27U,
            _ => return None,
        };
        Self::parse(text).ok()
    }
}

#[cfg(test)]
mod tests {
    use super::{Containers, OsdMap, Value};

    #[test]
    fn the_dell_map_parses() {
        let m = OsdMap::for_board("dell-up2718q").unwrap();
        assert_eq!((m.draw, m.show, m.ui_state, m.canvas), (0x29_5da8, 0x29_8a93, Some(0x46_e088), (3840, 2160)));
        assert_eq!(m.draw_regs, [3, 4, 5, 6]);
        assert_eq!(m.move_window, Some((0x29_8612, [3, 4, 5])));
        assert_eq!((m.present, m.idle_ui), (Some((0x29_7105, 3)), vec![0x10]));
        assert_eq!((m.fill, m.fill_all), (Some((0x29_6d7e, [3, 4, 5])), Some((0x29_6dfc, [3, 4]))));
        assert!(OsdMap::for_board("ktc-m27p20p").is_none(), "second-family maps are not first-family maps");
        assert!(OsdMap::embedded_gop("ktc-m27p20p").is_some_and(|m| m.gop.is_some() && m.text_source.is_some()));
    }

    /// The UP3218K data map with its `partitions` section replaced (or removed) and its board id set.
    fn up3218k(board: &str, partitions: Option<serde_json::Value>) -> String {
        let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../../data/osd/dell-up3218k.json");
        let mut v: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
        v["board"] = board.into();
        match partitions {
            Some(p) => v["partitions"] = p,
            None => drop(v.as_object_mut().unwrap().remove("partitions")),
        }
        v.to_string()
    }

    #[test]
    fn partitions_are_read_and_checked_against_the_board() {
        use serde_json::json;
        assert_eq!(OsdMap::for_board("dell-up2718q").unwrap().partitions, Containers::DELL);
        let data =
            OsdMap::parse(&up3218k("dell-up3218k", Some(json!({"bitmaps": "0811", "strings": "0821"})))).unwrap();
        assert_eq!(data.partitions, Containers::UP3218K);
        let shipped =
            OsdMap::parse(&up3218k("dell-up3218k", Some(json!({"bitmaps": "0811", "strings": "0821"})))).unwrap();
        assert_eq!(shipped, data);
        assert_eq!(OsdMap::parse(&up3218k("dell-up3218k", None)).unwrap().partitions, Containers::DELL, "default");
        for bad in [
            json!({"bitmaps": "0817", "strings": "0827"}),
            json!({"bitmaps": "0811"}),
            json!({"bitmaps": "0811", "strings": "0820"}),
            json!({"bitmaps": "zz", "strings": "0821"}),
        ] {
            assert!(
                OsdMap::parse(&up3218k("dell-up3218k", Some(bad.clone()))).unwrap_err().contains("partitions"),
                "{bad}"
            );
        }
        let other = up3218k("dell-up2718q", Some(json!({"bitmaps": "0811", "strings": "0821"})));
        assert!(OsdMap::parse(&other).is_err(), "another board may not name the UP3218K pair");
    }

    #[test]
    fn the_up3218k_maps_name_their_copy_step_and_idle_states() {
        for (id, pc, fill) in [("dell-up3218k", 0x27_ea21, 0x27_e7ee), ("dell-up3218k-m2t102", 0x27_de32, 0x27_dbff)] {
            let m = OsdMap::embedded_up3218k(id).unwrap();
            assert_eq!((m.fill.map(|f| f.0), m.fill_all.map(|f| f.0)), (Some(fill), Some(fill + 0x7e)), "{id}");
            assert_eq!((m.present, m.idle_ui), (Some((pc, 3)), vec![9, 2]), "{id}");
        }
        assert_eq!(OsdMap::embedded_gop("ktc-m27p20p").unwrap().idle_ui, [6]);
    }

    #[test]
    fn a_bad_document_names_the_field() {
        assert!(OsdMap::parse("{\"schema\":\"emu.osd.map/1\"}").unwrap_err().contains("draw.pc"));
    }
}
