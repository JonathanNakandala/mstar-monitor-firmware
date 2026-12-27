//! What the status line shows: the machine's [`Status`] and the loop's own facts ([`Extra`]).

use std::fmt::Write;

/// What the status line shows.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Status {
    /// Virtual ticks since the session started.
    pub tick: u32,
    /// UI state byte, if the board's map has one.
    pub ui: Option<u32>,
    /// Name of the UI state.
    pub menu: Option<String>,
    /// Focus window id.
    pub focus: Option<u32>,
}

/// What the strip adds to the machine's [`Status`]: the loop's own facts.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Extra {
    /// Kind of the last primitive drawn.
    pub last_draw: Option<u32>,
    /// Primitives the renderer saw and did not paint (all kinds, since the start).
    pub unpainted: u64,
    /// Colour gradients the renderer painted: these parts are approximate.
    pub gradients: u64,
    /// Virtual time is stopped by the user.
    pub paused: bool,
    /// The machine stopped: why.
    pub halted: Option<String>,
    /// Where the flight recorder wrote the report of the halt (shown from `.mstarfw` on).
    pub report: Option<String>,
    /// The last save, load or rewind, in a few words.
    pub notice: Option<String>,
    /// The save slot the keys F5 and F9 use.
    pub slot: Option<u8>,
    /// Show the OK hint while the Dell shortcut bar is up; the loop starts with it on.
    pub hint: bool,
    /// UI states of the closed OSD; empty: the Dell's ([`emu_osd::map::DEFAULT_IDLE_UI`]).
    pub idle_ui: Vec<u32>,
    /// What is plugged in (`SRC DP1 4K60`); `None` for a board without a source map.
    pub source: Option<String>,
    /// What the opt-in models say in a few words; `None` without them.
    pub models: Option<String>,
    /// The work-around quirk applied at load (`QUIRK ...`).
    pub quirk: Option<String>,
    /// UI state after the menu timed out, on a board where MENU may then not reopen it.
    pub timeout_ui: Option<u32>,
}

/// The Dell UI state of the shortcut bar the first OK opens, and the focus it has (ui 23, focus 3).
const SHORTCUT_UI: u32 = 0x17;
const SHORTCUT_FOCUS: u32 = 3;
/// The hint the status line adds there: the second OK opens the main menu.
pub const OK_HINT: &str = "OK again for menu";

impl Status {
    /// True while the Dell shortcut bar is the foreground state: UI state 0x17 named `shortcut-bar` with focus 3. Boards whose
    /// states have no name (every other family) never match, so the hint stays a Dell one.
    #[must_use]
    pub fn on_shortcut_bar(&self) -> bool {
        self.ui == Some(SHORTCUT_UI)
            && self.focus == Some(SHORTCUT_FOCUS)
            && self.menu.as_deref() == Some("shortcut-bar")
    }
}

impl Status {
    /// `TICK 123 UI 0X18 MAIN-MENU FOCUS 45` (the glyph font is upper case).
    #[must_use]
    pub fn line(&self) -> String {
        self.line_with(&Extra::default())
    }

    /// The line with the loop's facts: `OSD HIDDEN` (a closed-OSD UI state: the picture only), the last draw kind, the count of
    /// unpainted primitives and of (approximate) gradients, `PAUSED`, `HALTED reason`.
    #[must_use]
    pub fn line_with(&self, x: &Extra) -> String {
        let mut s = String::new();
        if let Some(h) = &x.halted {
            let _ = write!(s, "HALTED {}", h.to_uppercase());
            if let Some(r) = &x.report {
                let _ = write!(s, " REPORT {r}");
            }
            s.push(' ');
        }
        if let Some(q) = &x.quirk {
            let _ = write!(s, "{q} ");
        }
        if x.timeout_ui.is_some() && x.timeout_ui == self.ui {
            s.push_str("MENU TIMED OUT: RESET FROM MENU M ");
        }
        let _ = write!(s, "TICK {}", self.tick);
        if let Some(u) = self.ui {
            let _ = write!(s, " UI {u:#04x}");
        }
        if let Some(m) = &self.menu {
            let _ = write!(s, " {m}");
        }
        if let Some(f) = self.focus {
            let _ = write!(s, " FOCUS {f}");
        }
        let idle: &[u32] = if x.idle_ui.is_empty() { &[emu_osd::map::DEFAULT_IDLE_UI] } else { &x.idle_ui };
        if self.ui.is_some_and(|u| idle.contains(&u)) {
            s.push_str(" OSD HIDDEN");
        }
        if let Some(src) = &x.source {
            let _ = write!(s, " {src}");
        }
        if let Some(m) = &x.models {
            let _ = write!(s, " {m}");
        }
        if let Some(k) = x.last_draw {
            let _ = write!(s, " DRAW K{k}");
        }
        if x.unpainted > 0 {
            let _ = write!(s, " UNPAINTED {}", x.unpainted);
        }
        if x.gradients > 0 {
            let _ = write!(s, " GRADIENTS {} (APPROXIMATE)", x.gradients);
        }
        if x.paused {
            s.push_str(" PAUSED");
        }
        if x.hint && self.on_shortcut_bar() {
            let _ = write!(s, " {OK_HINT}");
        }
        if let Some(n) = &x.notice {
            let _ = write!(s, " {n}");
        }
        s
    }
}
