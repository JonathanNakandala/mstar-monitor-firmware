//! Lowering a source file through a board's source map: to event posts (`emu.events/1` names the board already has) and,
//! for a port whose map says so, to the receiver rows served at a time. The lowering knows nothing of registers beyond what
//! the map and `dp` name, and the content-marking flag of a signal never enters it.

use crate::dp::{DP_RX1_CAPTURE, Row, dp_rows_on};
use crate::error::{Result, err};
use crate::file::SourceFile;
use crate::map::{PortMap, SourceMap, Status};
use crate::timeline::{Action, Clock, Entry, PortState};
use crate::timing::Timing;
use std::collections::BTreeMap;

/// One board event to post.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EventPost {
    /// Clock of the post.
    pub clock: Clock,
    /// Count since the attach.
    pub at: u64,
    /// Board event name.
    pub event: String,
    /// The timeline entry it comes from, for explanations.
    pub from: String,
    /// Receiver rows the post attaches instead of the event's own fixed rows (`rows` of an `emu.events/1` entry, an event
    /// with a `signal` attach effect only): `(RIU byte address, value)`.
    pub rows: Option<Vec<(u32, u8)>>,
}

/// The result of lowering to events.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Lowered {
    /// Event posts in firing order.
    pub events: Vec<EventPost>,
    /// Things that have no effect on this board (a field without a consumer, a verb of a later phase).
    pub warnings: Vec<String>,
}

impl Lowered {
    /// The posts as an `emu.events/1` document for `board`.
    #[must_use]
    pub fn events_json(&self, board: &str) -> String {
        let events: Vec<_> = self
            .events
            .iter()
            .map(|e| {
                let mut v = serde_json::json!({ "at": { e.clock.word(): e.at }, "event": e.event });
                if let (Some(rows), Some(o)) = (&e.rows, v.as_object_mut()) {
                    o.insert("rows".to_owned(), rows.iter().map(|r| serde_json::json!([r.0, r.1])).collect());
                }
                v
            })
            .collect();
        serde_json::json!({ "schema": "emu.events/1", "board": board, "events": events }).to_string()
    }
}

fn port_of<'a>(map: &'a SourceMap, port: &str, at: &str) -> Result<&'a PortMap> {
    map.ports.get(port).ok_or_else(|| {
        let known: Vec<&str> = map.ports.keys().map(String::as_str).collect();
        err(at, format!("board {} has no port {port:?} in its source map (ports: {})", map.board, known.join(", ")))
    })
}

fn check_board(file: &SourceFile, map: &SourceMap) -> Result<()> {
    if file.board == map.board {
        Ok(())
    } else {
        Err(err("$.board", format!("the file is for {:?}, the source map is {:?}", file.board, map.board)))
    }
}

/// Lowers the timeline to board events.
///
/// # Errors
/// A port the map lacks; a plug or mode whose timing is not the one the board's plug event attaches (the existing event
/// attaches fixed rows; other timings are served by [`rows_at`] only); a blank on a port with no lock events.
pub fn lower_events(file: &SourceFile, map: &SourceMap) -> Result<Lowered> {
    check_board(file, map)?;
    let mut run = Run { file, map, out: Lowered::default(), blanked: BTreeMap::new(), active: BTreeMap::new() };
    for e in file.timeline.resolved() {
        run.entry(e)?;
    }
    run.out.events.sort_by_key(|p| (p.clock, p.at));
    run.out.warnings.dedup();
    Ok(run.out)
}

/// The state of one lowering pass.
pub(crate) struct Run<'a> {
    pub(crate) file: &'a SourceFile,
    pub(crate) map: &'a SourceMap,
    pub(crate) out: Lowered,
    pub(crate) blanked: BTreeMap<String, bool>,
    /// The rows each plugged port with computed rows serves now (see `lower_rows`).
    pub(crate) active: BTreeMap<String, Vec<Row>>,
}

impl Run<'_> {
    pub(crate) fn post(&mut self, e: &Entry, event: &str) {
        self.post_rows(e, event, None);
    }

    pub(crate) fn post_rows(&mut self, e: &Entry, event: &str, rows: Option<Vec<(u32, u8)>>) {
        let from = format!("$.timeline[{}] {}", e.index, e.action.verb());
        self.out.events.push(EventPost { clock: e.clock, at: e.at, event: event.to_owned(), from, rows });
    }

    pub(crate) fn warn(&mut self, at: &str, text: impl std::fmt::Display) {
        self.out.warnings.push(format!("{at}: {text}"));
    }

    fn entry(&mut self, e: &Entry) -> Result<()> {
        let at = format!("$.timeline[{}]", e.index);
        let Some(name) = e.action.port() else {
            self.warn(&at, "usb has no effect yet (S8, USB host detect)");
            return Ok(());
        };
        let pm = port_of(self.map, name, &format!("{at}.port"))?;
        match &e.action {
            Action::Plug { signal, .. } | Action::Mode { signal, .. } => self.plug_or_mode(e, &at, name, pm, signal)?,
            Action::Unplug { .. } => {
                self.blanked.insert(name.to_owned(), false);
                match &pm.source {
                    Some(src) if src.rows.is_some() => self.rows_unplug(e, name, &src.unplug),
                    Some(src) => self.post(e, &src.unplug),
                    None => self.warn(&at, format!("port {name}: no source events, nothing to post")),
                }
            }
            Action::Blank { .. } => {
                let lock = pm.lock.as_ref();
                let lock =
                    lock.ok_or_else(|| err(&at, format!("port {name} has no lock events on {}", self.map.board)))?;
                self.blanked.insert(name.to_owned(), true);
                self.post(e, &lock[0]);
            }
            Action::EdidChange { pulse, .. } => self.edid_change(e, &at, name, pm, *pulse),
            Action::HostRead { .. } | Action::Ddc { .. } => {} // run by `emu run --source` against the emulator's own models (S5)
            other => {
                let verb = other.verb();
                self.warn(&at, format!("{verb} has no effect in this phase (S8, S9: USB, audio and rate changes)"));
            }
        }
        Ok(())
    }

    fn plug_or_mode(&mut self, e: &Entry, at: &str, name: &str, pm: &PortMap, signal: &str) -> Result<()> {
        let Some(src) = &pm.source else {
            let board = &self.map.board;
            self.warn(
                at,
                format!("port {name} has status {}: no source events on {board}, nothing to post", pm.status.word()),
            );
            return Ok(());
        };
        if src.rows.is_some() {
            return self.rows_plug(e, at, name, pm, signal);
        }
        let state = self.file.signals.get(signal).ok_or_else(|| err(at, format!("unknown signal {signal:?}")))?;
        let fixed = Timing::named(src.fixed_timing.as_deref().unwrap_or("cta:97"), at)?;
        let t = &state.timing;
        if (t.hactive, t.vactive) != (fixed.hactive, fixed.vactive)
            || t.refresh_hz().to_bits() != fixed.refresh_hz().to_bits()
        {
            let msg = format!(
                "signal {signal:?} ({}) is not the {} the plug event of {name} attaches; `emu source lower --at` shows its rows, this port has no computed rows",
                t.name,
                src.fixed_timing.as_deref().unwrap_or("fixed timing")
            );
            return Err(err(at, msg));
        }
        for (field, value) in state.non_default_fields() {
            self.warn(
                at,
                format!("{field} {value}: no register consumer on port {name} ({}), no effect", pm.status.word()),
            );
        }
        let was_blanked = self.blanked.insert(name.to_owned(), false) == Some(true);
        if matches!(e.action, Action::Plug { .. }) {
            if was_blanked {
                let lock = pm.lock.as_ref().ok_or_else(|| err(at, "no lock events"))?;
                self.post(e, &lock[1]);
            } else {
                self.post(e, &src.plug);
            }
        }
        Ok(())
    }
}

/// The receiver rows served on `port` at `t` of `clock`, empty when unplugged or when the map has no rows for the port.
/// A blanked port serves the same rows with the lane lock nibbles at 0 (the level `lane_lock_lost_dp1` holds).
///
/// # Errors
/// A port the map lacks, a signal [`crate::dp_rows_on`] cannot serve (interlaced, link too slow).
pub fn rows_at(file: &SourceFile, map: &SourceMap, port: &str, clock: Clock, t: u64) -> Result<Vec<Row>> {
    check_board(file, map)?;
    let pm = port_of(map, port, "$.port")?;
    let states = file.timeline.states_at(clock, t, &file.signals);
    let Some(PortState::Plugged { signal, blanked }) = states.get(port) else { return Ok(Vec::new()) };
    let kind = pm.source.as_ref().and_then(|s| s.rows.as_deref());
    let (Some(state), Some(device)) = (file.signals.get(signal), file.device_on(port)) else { return Ok(Vec::new()) };
    if kind == Some("hdmi") {
        return crate::hdmi::hdmi_rows(state, u8::try_from(pm.rx).unwrap_or(u8::MAX)).map(|h| h.rows);
    }
    if kind != Some("dp_msa") || pm.status != Status::Located {
        return Ok(Vec::new());
    }
    let mut rows = dp_rows_on(state, &device.dp, pm.rx, pm.capture_base.unwrap_or(DP_RX1_CAPTURE))?;
    if *blanked {
        let lock = 0xA02C_185C - 0x1200 * (1 - pm.rx.min(1));
        rows.iter_mut().filter(|r| r.address == lock || r.address == lock + 1).for_each(|r| r.value = 0);
    }
    Ok(rows)
}

/// The entries of the timeline that [`lower_events`] posts nothing for (for `explain`).
#[must_use]
pub fn silent_entries(file: &SourceFile) -> Vec<&Entry> {
    file.timeline
        .resolved()
        .iter()
        .filter(|e| matches!(e.action, Action::HostRead { .. } | Action::Ddc { .. } | Action::Usb { .. }))
        .collect()
}
