//! The second rule family of `emu.osd.map/1`: hardware graphics windows. The firmware has no draw primitive; it sets the
//! geometry of a window (left, right, top, bottom), writes it through one register writer and tells an item focus setter which
//! menu item has the focus. Optional fields of a map: `family` (a name, or an object with `name`), `draw.rect_order`, `focus`
//! and the `text_source` block (`textsrc`). Maps without them are the first family (the draw primitive) and parse as before.

use serde_json::Value;

/// Order of the four half words of a rectangle record.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RectOrder {
    /// x, y, width, height (the default: the Dell).
    Xywh,
    /// left, right, top, bottom (the window geometry setter of the second family).
    Ltrb,
}

/// The item focus setter: item index and a pointer to a `stride`-byte item entry.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Focus {
    /// Entry of the function.
    pub pc: u32,
    /// Register holding the item index.
    pub index_reg: usize,
    /// Register holding the entry pointer.
    pub entry_reg: usize,
    /// Bytes per item entry.
    pub stride: u32,
}

/// The register writer of the window bank: device, register, value and mask registers.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Regw {
    /// Entry of the function.
    pub pc: u32,
    /// Registers (r-numbers): device, register, value, mask.
    pub regs: [usize; 4],
    /// The register bank the windows use (0x1f00).
    pub bank: u32,
}

/// What a `gop-windows` map adds.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct GopSpec {
    /// Rectangle order at the geometry setter.
    pub rect_order: RectOrder,
    /// Register holding the window type at the geometry setter.
    pub type_reg: usize,
    /// The register writer, if the map names it (not hooked: it documents where the geometry ends up).
    pub regw: Option<Regw>,
    /// The item focus setter.
    pub focus: Option<Focus>,
    /// The byte holding the focused item (0xff: none).
    pub focus_byte: Option<u32>,
    /// UI state byte value of the closed OSD (the idle state).
    pub idle_ui: Option<u32>,
}

fn num(v: &Value) -> Option<u32> {
    match v {
        Value::Number(n) => n.as_u64().and_then(|n| u32::try_from(n).ok()),
        Value::String(s) => s.strip_prefix("0x").map_or_else(|| s.parse().ok(), |h| u32::from_str_radix(h, 16).ok()),
        _ => None,
    }
}

fn reg(v: Option<&Value>) -> Option<usize> {
    v.and_then(num).map(|n| n as usize).filter(|n| *n < 32)
}

/// Reads the optional second-family fields; `None` for a first-family map.
///
/// # Errors
/// A text naming a malformed field.
pub(crate) fn parse(v: &Value) -> Result<Option<GopSpec>, String> {
    let fam = v.get("family");
    let name = fam.and_then(|f| f.as_str().or_else(|| f.get("name").and_then(Value::as_str)));
    if name != Some("gop-windows") {
        return Ok(None);
    }
    let f = |k: &str| fam.and_then(|f| f.get(k));
    let order = v.get("draw").and_then(|d| d.get("rect_order")).or_else(|| f("rect_order")).and_then(Value::as_str);
    let rect_order = match order {
        Some("ltrb") => RectOrder::Ltrb,
        Some("xywh") | None => RectOrder::Xywh,
        Some(o) => return Err(format!("emu.osd.map/1: rect_order {o:?} is not xywh or ltrb")),
    };
    let regw = f("regw").and_then(|r| {
        let r = |k: &str| reg(r.get(k));
        Some(Regw {
            pc: num(f("regw")?.get("pc")?)?,
            regs: [r("device_reg")?, r("register_reg")?, r("value_reg")?, r("mask_reg")?],
            bank: f("regw")?.get("window_bank").and_then(num).unwrap_or(0x1f00),
        })
    });
    let focus = f("focus").and_then(|r| {
        Some(Focus {
            pc: num(r.get("pc")?)?,
            index_reg: reg(r.get("index_reg"))?,
            entry_reg: reg(r.get("entry_reg"))?,
            stride: r.get("entry_stride").and_then(num).unwrap_or(0x30),
        })
    });
    let st = |k: &str| v.get("state").and_then(|s| s.get(k)).and_then(num);
    Ok(Some(GopSpec {
        rect_order,
        type_reg: reg(f("geom").and_then(|g| g.get("type_reg"))).unwrap_or(5),
        regw,
        focus,
        focus_byte: f("focus").and_then(|r| r.get("focus_byte")).and_then(num).or_else(|| st("focus_byte")),
        idle_ui: st("idle_ui"),
    }))
}
