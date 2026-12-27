//! What is plugged into the monitor's ports, as the window sees it. Pure: no machine. A menu verb becomes an
//! `emu.source/1` timeline (the ports as they are now, then the verb), which `emu-source` lowers through the board's source
//! map into an `emu.events/1` schedule; no register row is written here. Applying the schedule is [`crate::app_source`]'s job.

use crate::source_lower::strip;
use emu_source::{Action, Clock, PortState, SourceFile, SourceMap, embedded_map, lower_events};
use serde_json::{Value, json};
use std::collections::BTreeMap;

pub use crate::source_signal::{DEFAULT_PRESET, HOTPLUG_GAP, PRESETS, Signal, Verb, preset_signal};

/// A port with a cable.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Plugged {
    /// The signal.
    pub signal: Signal,
    /// Lock lost.
    pub blanked: bool,
}

/// An opened `emu.source/1` file.
#[derive(Clone, Debug)]
pub(crate) struct Opened {
    pub(crate) text: String,
    pub(crate) file: SourceFile,
    pub(crate) start: u32,
    /// Its timeline is still what drives the ports (a menu verb ends that).
    pub(crate) replaying: bool,
}

/// What a verb or a file lowers to.
#[derive(Clone, Debug)]
pub struct Lowering {
    /// The `emu.events/1` document to attach.
    pub schedule: String,
    /// What has no effect on the board, about the port the verb names (all of them for a file).
    pub warnings: Vec<String>,
}

/// The ports of one board.
#[derive(Clone, Debug, Default)]
pub struct Panel {
    pub(crate) map: Option<SourceMap>,
    ports: BTreeMap<String, Plugged>,
    pub(crate) last: BTreeMap<String, Signal>,
    pub(crate) opened: Option<Opened>,
}

/// Parses a file for this window: the board must match and the host verbs (which need `emu run`) are refused.
fn parse_for(text: &str, map: &SourceMap) -> Result<SourceFile, String> {
    let file = SourceFile::parse(text).map_err(|e| e.to_string())?;
    if file.board != map.board {
        return Err(format!("the file is for {}, the machine is {}", file.board, map.board));
    }
    let host = |a: &Action| matches!(a, Action::HostRead { .. } | Action::EdidChange { .. } | Action::Ddc { .. });
    if let Some(e) = file.timeline.resolved().iter().find(|e| host(&e.action)) {
        return Err(format!("$.timeline[{}]: host verbs are not served in the window (use emu run)", e.index));
    }
    Ok(file)
}

impl Panel {
    /// The panel of `board`; a board without a source map gets a disabled menu.
    #[must_use]
    pub fn new(board: &str) -> Self {
        Self::with_map(embedded_map(board).ok().flatten())
    }

    /// The panel of a board whose source map is `map` ([`crate::side::source_map`]).
    #[must_use]
    pub fn with_map(map: Option<SourceMap>) -> Self {
        Self { map, ..Self::default() }
    }

    /// The board's source map, if it has one.
    #[must_use]
    pub fn map(&self) -> Option<&SourceMap> {
        self.map.as_ref()
    }

    /// The ports with a cable at tick `now` (an opened file's timeline moves them).
    #[must_use]
    pub fn ports(&self, now: u32) -> BTreeMap<String, Plugged> {
        let Some(o) = self.opened.as_ref().filter(|o| o.replaying) else { return self.ports.clone() };
        let elapsed = u64::from(now.saturating_sub(o.start));
        // instruction counts are not known here: an `insns` timeline shows its final state
        let mut states = o.file.timeline.states_at(Clock::Insns, u64::MAX, &o.file.signals);
        states.extend(o.file.timeline.states_at(Clock::Ticks, elapsed, &o.file.signals));
        let plugged = |(port, s): (String, PortState)| match s {
            PortState::Plugged { signal, blanked } => Some((port, Plugged { signal: Signal::File(signal), blanked })),
            PortState::Unplugged => None,
        };
        states.into_iter().filter_map(plugged).collect()
    }

    /// The status line's words: `SRC DP1 4K60, HDMI1 1080p60 BLANKED`; `None` without a map.
    #[must_use]
    pub fn line(&self, now: u32) -> Option<String> {
        self.map.as_ref()?;
        let ports = self.ports(now);
        let words: Vec<String> = ports
            .iter()
            .map(|(n, p)| format!("{n} {}{}", p.signal.label(), if p.blanked { " BLANKED" } else { "" }))
            .collect();
        let shown = if words.is_empty() { "NONE".to_owned() } else { words.join(", ") };
        Some(format!("SRC {}", shown.to_uppercase()))
    }

    /// Why a port cannot take `verb` now, or `None` if it can.
    #[must_use]
    pub fn refusal(&self, port: &str, verb: &Verb, now: u32) -> Option<String> {
        let Some(map) = &self.map else { return Some("no source map for this board".into()) };
        let Some(pm) = map.ports.get(port) else { return Some(format!("no port {port}")) };
        let Some(src) = &pm.source else {
            return Some(format!("{port} is {}: no source events", pm.status.word()));
        };
        let on = self.ports(now).get(port).cloned();
        let plugged = on.is_some();
        let locked = on.as_ref().is_some_and(|p| !p.blanked);
        let why = match verb {
            Verb::Preset(id) => {
                if preset_signal(id).is_none() {
                    return Some(format!("no preset {id}"));
                }
                // a port without computed rows attaches its plug event's fixed rows only
                (src.rows.is_none() && id != DEFAULT_PRESET).then_some("attaches fixed rows only")
            }
            Verb::Plug => locked.then_some("is already plugged"),
            Verb::Unplug => (!plugged).then_some("has no cable"),
            Verb::Blank if pm.lock.is_none() => Some("has no lock events"),
            Verb::Blank | Verb::Hotplug => (!locked).then_some("has no signal"),
        };
        why.map(|w| format!("{port} {w}"))
    }

    pub(crate) fn keep(&mut self, ports: BTreeMap<String, Plugged>) {
        self.last.extend(ports.iter().map(|(n, p)| (n.clone(), p.signal.clone())));
        self.ports = ports;
    }

    /// Opens a source file at tick `now`: its whole timeline, as `emu run --source` lowers it.
    ///
    /// # Errors
    /// A bad file, another board's, host verbs, or what the lowering refuses.
    pub fn open(&mut self, text: &str, now: u32) -> Result<Lowering, String> {
        let map = self.map.clone().ok_or("no source map for this board")?;
        let file = parse_for(text, &map)?;
        let lowered = lower_events(&file, &map).map_err(|e| e.to_string())?;
        let warnings = lowered.warnings.iter().map(|w| strip(w)).collect();
        self.ports.clear();
        self.last.clear();
        self.opened = Some(Opened { text: text.to_owned(), file, start: now, replaying: true });
        Ok(Lowering { schedule: lowered.events_json(&map.board), warnings })
    }

    /// The window's own plug of dp1 (start-up, F1) on a board whose map says `direct_rows`: dp1 alone at the default
    /// preset, with computed rows. `None`: the board's stock event serves it.
    pub fn direct_plug(&mut self, event: &str, now: u32) -> Option<Result<Lowering, String>> {
        let src = self.map.as_ref()?.ports.get("dp1")?.source.as_ref()?;
        if !src.direct_rows || src.plug != event {
            return None;
        }
        self.ports.clear();
        if let Some(o) = &mut self.opened {
            o.replaying = false;
        }
        Some(self.apply("dp1", &Verb::Preset(DEFAULT_PRESET.into()), now))
    }

    /// The window posted a plug or unplug event itself (start-up, F1, F2): the stock 4K60 on dp1, or nothing.
    pub fn direct(&mut self, event: &str) {
        let mut ports = BTreeMap::new();
        match event {
            "source_plug_dp1" => {
                let signal = Signal::Preset(DEFAULT_PRESET.into());
                ports.insert("dp1".to_owned(), Plugged { signal, blanked: false });
            }
            "source_unplug_dp1" => {}
            _ => return,
        }
        if self.map.as_ref().is_some_and(|m| m.ports.contains_key("dp1")) {
            self.keep(ports);
            if let Some(o) = &mut self.opened {
                o.replaying = false;
            }
        }
    }

    /// The state as text, for checkpoints and state files.
    #[must_use]
    pub fn note(&self) -> String {
        let port = |p: &Plugged| match &p.signal {
            Signal::Preset(id) => json!({"preset": id, "blanked": p.blanked}),
            Signal::File(name) => json!({"signal": name, "blanked": p.blanked}),
        };
        let ports: serde_json::Map<String, Value> = self.ports.iter().map(|(n, p)| (n.clone(), port(p))).collect();
        let file = self.opened.as_ref();
        let file = file.map(|o| json!({"text": o.text, "start": o.start, "replaying": o.replaying}));
        json!({"ports": ports, "file": file}).to_string()
    }

    /// Puts back a [`Panel::note`]; anything unreadable gives empty ports.
    pub fn restore(&mut self, note: &str) {
        let v: Value = serde_json::from_str(note).unwrap_or(Value::Null);
        let map = self.map.as_ref();
        self.opened = v["file"].as_object().and_then(|f| {
            let text = f.get("text")?.as_str()?.to_owned();
            let file = parse_for(&text, map?).ok()?;
            let start = u32::try_from(f.get("start")?.as_u64()?).ok()?;
            Some(Opened { text, file, start, replaying: f.get("replaying")?.as_bool()? })
        });
        let port = |p: &Value| {
            let preset = p["preset"].as_str().map(|s| Signal::Preset(s.to_owned()));
            let signal = preset.or_else(|| p["signal"].as_str().map(|s| Signal::File(s.to_owned())))?;
            Some(Plugged { signal, blanked: p["blanked"].as_bool().unwrap_or(false) })
        };
        let ports = v["ports"].as_object().into_iter().flatten();
        let ports = ports.filter_map(|(n, p)| Some((n.clone(), port(p)?))).collect();
        self.keep(ports);
    }
}
