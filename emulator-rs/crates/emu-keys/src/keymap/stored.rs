//! Stored focus graphs and walks as text. A graph file lists, per visited page, the windows the decoder found with a
//! navigation array or a key array (`page N windows M`, then `w ID UP DOWN LEFT RIGHT | VK:ACTION ...`, `-` for no
//! navigation array); a walk file lists what a run showed. Both hold ids and numbers only, so a fixture can be committed
//! and replayed offline against the decoder's own structures.

use super::windows::{KeyEvent, KeyMapModel, NO_WINDOW, PageModel, Window};

/// Parses a graph file into a model: page `N` of the file becomes `pages[N - 1]`; pages never named stay empty.
///
/// # Errors
/// A text naming the line that does not parse.
pub fn parse_graph(text: &str) -> Result<KeyMapModel, String> {
    let mut model = KeyMapModel::default();
    let mut page = 0usize;
    for (n, raw) in text.lines().enumerate() {
        let line = raw.trim();
        let bad = |what: &str| format!("graph line {}: {what}: {raw:?}", n + 1);
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let words: Vec<&str> = line.split_whitespace().collect();
        match words.first().copied() {
            Some("page") => {
                page = words.get(1).and_then(|w| w.parse().ok()).ok_or_else(|| bad("page id"))?;
                let count: usize = words.get(3).and_then(|w| w.parse().ok()).ok_or_else(|| bad("window count"))?;
                while model.pages.len() < page {
                    let id = model.pages.len() + 1;
                    model.pages.push(PageModel { id, windows: vec![], nav: vec![], default_focus: NO_WINDOW, list: 0 });
                }
                let p = model.pages.get_mut(page - 1).ok_or_else(|| bad("page index"))?;
                p.windows = vec![Window { class: 0, data_ptr: 0, init_state: 0, nav_ptr: 0, key_ptr: 0 }; count];
                p.nav = vec![None; count];
            }
            Some("w") => {
                let id: usize = words.get(1).and_then(|w| w.parse().ok()).ok_or_else(|| bad("window id"))?;
                let bar = words.iter().position(|w| *w == "|").ok_or_else(|| bad("missing |"))?;
                let nav: Vec<Option<u16>> = words.get(2..bar).unwrap_or(&[]).iter().map(|w| w.parse().ok()).collect();
                let p = page.checked_sub(1).and_then(|i| model.pages.get_mut(i)).ok_or_else(|| bad("no page"))?;
                if nav.len() != 4 {
                    return Err(bad("navigation width"));
                }
                let (Some(win), Some(slot)) = (p.windows.get_mut(id), p.nav.get_mut(id)) else {
                    return Err(bad("window id past the window count"));
                };
                if let [Some(a), Some(b), Some(c), Some(d)] = nav[..] {
                    *slot = Some([a, b, c, d]);
                }
                let mut keys = Vec::new();
                for w in words.get(bar + 1..).unwrap_or(&[]) {
                    let (vk, action) = w.split_once(':').ok_or_else(|| bad("key word"))?;
                    keys.push(KeyEvent {
                        vk: vk.parse().map_err(|_| bad("vk"))?,
                        action: action.parse().map_err(|_| bad("action"))?,
                    });
                }
                if !keys.is_empty() {
                    let ptr = u32::try_from((page << 16) | (id + 1)).map_err(|_| bad("pointer"))?;
                    win.key_ptr = ptr;
                    model.key_arrays.insert(ptr, keys);
                }
            }
            _ => return Err(bad("unknown line")),
        }
    }
    Ok(model)
}

/// One step of a poke-assisted walk: a dispatcher event with the virtual key it stands for, or an assisted jump.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct EventStep {
    /// Event number given to the page-event dispatcher (0 for a jump).
    pub event: u32,
    /// Virtual key the event stands for (0 for a jump).
    pub vk: u8,
    /// Focus after the call.
    pub focus: u16,
    /// For a jump: the window `SetFocus` was asked for.
    pub jump: Option<u16>,
}

/// A poke-assisted dispatcher walk (LG).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EventWalk {
    /// Page the window system was opened on.
    pub page: usize,
    /// Focus right after the open.
    pub open: u16,
    /// The steps.
    pub steps: Vec<EventStep>,
}

fn nums(words: &[&str], at: usize, line: &str) -> Result<u32, String> {
    words.get(at).and_then(|w| w.parse().ok()).ok_or_else(|| format!("walk line {line:?}: number {at}"))
}

/// Parses a dispatcher walk (`mode`, `page N`, `open F`, `step EVENT VK FOCUS`, `jump TARGET FOCUS`).
///
/// # Errors
/// A text naming the line that does not parse.
pub fn parse_event_walk(text: &str) -> Result<EventWalk, String> {
    let mut w = EventWalk { page: 0, open: NO_WINDOW, steps: vec![] };
    for raw in text.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')) {
        let k: Vec<&str> = raw.split_whitespace().collect();
        match k.first().copied().unwrap_or_default() {
            "mode" => {}
            "page" => w.page = usize::try_from(nums(&k, 1, raw)?).map_err(|e| e.to_string())?,
            "open" => w.open = u16::try_from(nums(&k, 1, raw)?).map_err(|e| e.to_string())?,
            "step" => w.steps.push(EventStep {
                event: nums(&k, 1, raw)?,
                vk: u8::try_from(nums(&k, 2, raw)?).map_err(|e| e.to_string())?,
                focus: u16::try_from(nums(&k, 3, raw)?).map_err(|e| e.to_string())?,
                jump: None,
            }),
            "jump" => w.steps.push(EventStep {
                event: 0,
                vk: 0,
                focus: u16::try_from(nums(&k, 2, raw)?).map_err(|e| e.to_string())?,
                jump: Some(u16::try_from(nums(&k, 1, raw)?).map_err(|e| e.to_string())?),
            }),
            _ => return Err(format!("walk line {raw:?}: unknown")),
        }
    }
    Ok(w)
}

/// One tap of a real-key walk: the ADC key code (`u` for a gap with no key) and the mode (page id) and focus after it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Tap {
    /// Key code as written.
    pub code: String,
    /// Mode word (page id) after the tap.
    pub mode: usize,
    /// Focus after the tap.
    pub focus: u16,
}

/// A real-key walk (Samsung): timing and the taps.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TapWalk {
    /// Ticks a key is held.
    pub hold: u32,
    /// Ticks between taps.
    pub gap: u32,
    /// Tick of the first tap.
    pub first: u32,
    /// Mode and focus before the first tap.
    pub start: (usize, u16),
    /// The taps.
    pub taps: Vec<Tap>,
}

/// Parses a tap walk (`hold`, `gap`, `first`, `start MODE FOCUS`, `tap CODE MODE FOCUS`).
///
/// # Errors
/// A text naming the line that does not parse.
pub fn parse_tap_walk(text: &str) -> Result<TapWalk, String> {
    let mut w = TapWalk { hold: 0, gap: 0, first: 0, start: (0, NO_WINDOW), taps: vec![] };
    for raw in text.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')) {
        let k: Vec<&str> = raw.split_whitespace().collect();
        let mode = |i| nums(&k, i, raw).and_then(|v| usize::try_from(v).map_err(|e| e.to_string()));
        let focus = |i| nums(&k, i, raw).and_then(|v| u16::try_from(v).map_err(|e| e.to_string()));
        match k.first().copied().unwrap_or_default() {
            "mode" => {}
            "hold" => w.hold = nums(&k, 1, raw)?,
            "gap" => w.gap = nums(&k, 1, raw)?,
            "first" => w.first = nums(&k, 1, raw)?,
            "start" => w.start = (mode(1)?, focus(2)?),
            "tap" => w.taps.push(Tap {
                code: (*k.get(1).ok_or_else(|| format!("walk line {raw:?}: code"))?).to_owned(),
                mode: mode(2)?,
                focus: focus(3)?,
            }),
            _ => return Err(format!("walk line {raw:?}: unknown")),
        }
    }
    Ok(w)
}

/// What the decoder can say about one tap (the page and focus before and after).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TapClass {
    /// No key (`u`) or nothing changed.
    Unchanged,
    /// The page changed; the executor decides where, the decoder only checks the focus on the new page.
    PageChange,
    /// The focus moved inside a page between two windows with the same key words (peers of one list); the effect of the
    /// key action is executor code, not a navigation array, so the step is assisted.
    PeerMove,
    /// The focus moved to a window the decoder does not list or whose key words differ.
    Unexplained,
}

/// Whether the decoder lists `focus` on `page` (a navigation array or a key array).
#[must_use]
pub fn listed(model: &KeyMapModel, page: usize, focus: u16) -> bool {
    focus == NO_WINDOW
        || model.page(page).is_some_and(|p| {
            p.nav.get(usize::from(focus)).copied().flatten().is_some() || model.keys_of(page, focus).is_some()
        })
}

/// Classifies one tap.
#[must_use]
pub fn classify(model: &KeyMapModel, before: (usize, u16), after: (usize, u16)) -> TapClass {
    if before == after {
        return TapClass::Unchanged;
    }
    if before.0 != after.0 {
        return if listed(model, after.0, after.1) { TapClass::PageChange } else { TapClass::Unexplained };
    }
    let (a, b) = (model.keys_of(before.0, before.1), model.keys_of(after.0, after.1));
    match (a, b) {
        (Some(x), Some(y)) if x == y => TapClass::PeerMove,
        _ => TapClass::Unexplained,
    }
}

/// The decoder's action for virtual key `vk` in `focus` on `page` (the first key word with that vk).
#[must_use]
pub fn action_of(model: &KeyMapModel, page: usize, focus: u16, vk: u8) -> Option<u16> {
    model.keys_of(page, focus)?.iter().find(|e| e.vk == vk).map(|e| e.action)
}
