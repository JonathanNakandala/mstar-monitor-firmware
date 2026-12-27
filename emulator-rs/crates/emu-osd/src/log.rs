//! The in-memory draw log and its `emu.osd.log/1` JSON form.

use serde_json::{Value, json};
use std::cell::RefCell;
use std::rc::Rc;

/// Schema name of the exported log.
pub const SCHEMA: &str = "emu.osd.log/1";
/// Draw record bytes a trimmed export keeps (fill colour, bitmap index, string id): the rule for tracked files.
pub const TRIMMED_BYTES: usize = 4;
/// Entries kept at most (more are counted, not stored).
pub const CAP: usize = 4_000_000;

/// One call of the draw primitive.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Draw {
    /// Primitive kind (r3): 2 fill, 3 static text, 4 bitmap, 5 rectangle, 6 dynamic text.
    pub kind: u32,
    /// Rectangle x, y, w, h.
    pub rect: [i32; 4],
    /// The record bytes read at the record pointer (up to `record_bytes`).
    pub rec: Vec<u8>,
    /// Device context (r5).
    pub dc: u32,
    /// Tick word at the call.
    pub tick: u32,
    /// Kind 6: the UTF-16 string the record points at (vendor text: full exports only).
    pub text: Option<String>,
}

/// One log entry.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Entry {
    /// A call of the draw primitive.
    Draw(Draw),
    /// A call of `ShowWindow`.
    Show {
        /// Window id.
        hwnd: u32,
        /// Show flag.
        on: u32,
        /// Tick word.
        tick: u32,
        /// Last descendant id of the window in the position table (the windows a hide takes with it), if read.
        last: Option<u32>,
    },
    /// The position record of a window just before its `ShowWindow`: `WINDOWPOSDATA` parent id, and x, y, w, h in the
    /// page block's coordinates (the block origin is added by the renderer).
    Geom {
        /// Window id.
        hwnd: u32,
        /// Parent id.
        parent: u32,
        /// X, y, w, h of the record.
        rect: [i32; 4],
    },
    /// The firmware copied this rectangle of the back buffer towards the screen.
    Present {
        /// X, y, w, h.
        rect: [i32; 4],
        /// Tick word.
        tick: u32,
    },
    /// The firmware filled this rectangle of one of its OSD buffers, outside the draw primitive.
    Clear {
        /// Buffer id; 0 is the off-screen buffer, the others are displayed.
        buffer: u32,
        /// ARGB colour.
        argb: u32,
        /// X, y, w, h.
        rect: [i32; 4],
        /// Tick word.
        tick: u32,
    },
    /// A call of `MoveWindow`: the window now sits at (x, y), absolute coordinates.
    Move {
        /// Window id.
        hwnd: u32,
        /// X.
        x: i32,
        /// Y.
        y: i32,
        /// Tick word.
        tick: u32,
    },
    /// OSD engine byte stores (offset from [`crate::cell::FIRST_HANDLE`], value): vendor art, full exports only.
    Cell {
        /// The stores in order.
        writes: Vec<(u16, u8)>,
        /// Tick word.
        tick: u32,
    },
    /// A marker the driver put in (a key, a settle point) with the UI state byte at that moment.
    Mark {
        /// Text.
        label: String,
        /// Tick word.
        tick: u32,
        /// UI state byte, if known.
        ui: Option<u32>,
    },
}

#[derive(Default)]
struct Inner {
    entries: Vec<Entry>,
    dropped: u64,
}

/// A shared handle on the log the hooks append to.
#[derive(Clone, Default)]
pub struct OsdLog(Rc<RefCell<Inner>>);

impl OsdLog {
    /// An empty log.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Appends an entry (counted as dropped past [`CAP`]).
    pub fn push(&self, e: Entry) {
        let mut i = self.0.borrow_mut();
        if i.entries.len() < CAP {
            i.entries.push(e);
        } else {
            i.dropped += 1;
        }
    }

    /// Entries so far.
    #[must_use]
    pub fn len(&self) -> usize {
        self.0.borrow().entries.len()
    }

    /// True if nothing was logged.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Entries not stored because of the cap.
    #[must_use]
    pub fn dropped(&self) -> u64 {
        self.0.borrow().dropped
    }

    /// A copy of the entries from index `from` on.
    #[must_use]
    pub fn since(&self, from: usize) -> Vec<Entry> {
        self.0.borrow().entries.get(from..).map(<[Entry]>::to_vec).unwrap_or_default()
    }

    /// Keeps the first `n` entries (a state was loaded: the later ones belong to a future that did not happen).
    pub fn truncate(&self, n: usize) {
        self.0.borrow_mut().entries.truncate(n);
    }

    /// Replaces all entries (a state from a file brings its own log).
    pub fn replace(&self, entries: Vec<Entry>) {
        self.0.borrow_mut().entries = entries;
    }

    /// A copy of all entries.
    #[must_use]
    pub fn entries(&self) -> Vec<Entry> {
        self.since(0)
    }
}

/// Lower-case hex of bytes.
pub(crate) fn hex(b: &[u8]) -> String {
    use std::fmt::Write;
    b.iter().fold(String::with_capacity(2 * b.len()), |mut s, x| {
        let _ = write!(s, "{x:02x}");
        s
    })
}

fn unhex(s: &str) -> Option<Vec<u8>> {
    (0..s.len() / 2).map(|i| u8::from_str_radix(s.get(2 * i..2 * i + 2)?, 16).ok()).collect()
}

/// The `emu.osd.log/1` document. `full` keeps whole records and the strings of kind 6 (vendor bytes: only for
/// git-ignored files); otherwise records are cut to [`TRIMMED_BYTES`] and no strings are written.
#[must_use]
pub fn to_json(board: &str, entries: &[Entry], full: bool) -> Value {
    let list: Vec<Value> = entries
        .iter()
        .map(|e| match e {
            Entry::Draw(d) => {
                let keep = if full { d.rec.len() } else { d.rec.len().min(TRIMMED_BYTES) };
                let mut v = json!({"op": "draw", "type": d.kind, "rect": d.rect, "rec": hex(d.rec.get(..keep).unwrap_or(&[])),
                    "dc": d.dc, "tick": d.tick});
                if let (true, Some(t)) = (full, &d.text) {
                    v["text"] = json!(t);
                }
                v
            }
            Entry::Show { hwnd, on, tick, last } => {
                let mut v = json!({"op": "show", "hwnd": hwnd, "on": on, "tick": tick});
                if let Some(l) = last {
                    v["last"] = json!(l);
                }
                v
            }
            Entry::Geom { hwnd, parent, rect } => json!({"op": "geom", "hwnd": hwnd, "parent": parent, "rect": rect}),
            Entry::Present { rect, tick } => json!({"op": "present", "rect": rect, "tick": tick}),
            Entry::Clear { buffer, argb, rect, tick } => {
                json!({"op": "clear", "buffer": buffer, "argb": argb, "rect": rect, "tick": tick})
            }
            Entry::Move { hwnd, x, y, tick } => json!({"op": "move", "hwnd": hwnd, "x": x, "y": y, "tick": tick}),
            Entry::Cell { writes, tick } => {
                let mut v = json!({"op": "cell", "count": writes.len(), "tick": tick});
                if full {
                    v["w"] = json!(hex(&crate::cell::pack(writes)));
                }
                v
            }
            Entry::Mark { label, tick, ui } => json!({"op": "mark", "label": label, "tick": tick, "ui": ui}),
        })
        .collect();
    json!({"schema": SCHEMA, "board": board, "detail": if full { "full" } else { "trimmed" }, "entries": list})
}

fn field(v: &Value, k: &str) -> u32 {
    v.get(k).and_then(Value::as_u64).and_then(|n| u32::try_from(n).ok()).unwrap_or(0)
}

/// The `rect` field of an entry: exactly four numbers.
fn rect4(e: &Value, op: &str) -> Result<[i32; 4], String> {
    let rect: Vec<i32> = e
        .get("rect")
        .and_then(Value::as_array)
        .map_or_else(Vec::new, |a| a.iter().filter_map(|n| n.as_i64().and_then(|n| i32::try_from(n).ok())).collect());
    <[i32; 4]>::try_from(rect).map_err(|_| format!("emu.osd.log/1: a {op} has no 4-number rect"))
}

/// Reads an `emu.osd.log/1` document (also the stored `emulator_capture` lists: a bare array of `draw`/`show` objects).
///
/// # Errors
/// A text naming what is wrong.
pub fn from_json(v: &Value) -> Result<Vec<Entry>, String> {
    let list = v.get("entries").or(Some(v)).and_then(Value::as_array).ok_or("emu.osd.log/1: no entries list")?;
    let mut out = Vec::new();
    for e in list {
        match e.get("op").and_then(Value::as_str) {
            Some("draw") => {
                let rect = rect4(e, "draw")?;
                let rec = e.get("rec").and_then(Value::as_str).and_then(unhex).ok_or("emu.osd.log/1: bad rec hex")?;
                let text = e.get("text").and_then(Value::as_str).map(str::to_owned);
                out.push(Entry::Draw(Draw {
                    kind: field(e, "type"),
                    rect,
                    rec,
                    dc: field(e, "dc"),
                    tick: field(e, "tick"),
                    text,
                }));
            }
            Some("show") => {
                let last = e.get("last").and_then(Value::as_u64).and_then(|n| u32::try_from(n).ok());
                out.push(Entry::Show { hwnd: field(e, "hwnd"), on: field(e, "on"), tick: field(e, "tick"), last });
            }
            Some("geom") => {
                let rect = rect4(e, "geom")?;
                out.push(Entry::Geom { hwnd: field(e, "hwnd"), parent: field(e, "parent"), rect });
            }
            Some("present") => out.push(Entry::Present { rect: rect4(e, "present")?, tick: field(e, "tick") }),
            Some("clear") => out.push(Entry::Clear {
                buffer: field(e, "buffer"),
                argb: field(e, "argb"),
                rect: rect4(e, "clear")?,
                tick: field(e, "tick"),
            }),
            Some("move") => out.push(Entry::Move {
                hwnd: field(e, "hwnd"),
                x: e.get("x").and_then(Value::as_i64).and_then(|n| i32::try_from(n).ok()).unwrap_or(0),
                y: e.get("y").and_then(Value::as_i64).and_then(|n| i32::try_from(n).ok()).unwrap_or(0),
                tick: field(e, "tick"),
            }),
            Some("cell") => {
                let bytes = unhex(e.get("w").and_then(Value::as_str).unwrap_or(""));
                let writes = crate::cell::unpack(&bytes.ok_or_else(|| format!("{SCHEMA}: cell stores are not hex"))?);
                out.push(Entry::Cell { writes, tick: field(e, "tick") });
            }
            Some("mark") => out.push(Entry::Mark {
                label: e.get("label").and_then(Value::as_str).unwrap_or("").to_owned(),
                tick: field(e, "tick"),
                ui: e.get("ui").and_then(Value::as_u64).and_then(|n| u32::try_from(n).ok()),
            }),
            _ => {}
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests;
