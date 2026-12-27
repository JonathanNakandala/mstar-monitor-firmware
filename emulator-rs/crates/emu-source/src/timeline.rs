//! The timeline of an `emu.source/1` file: entries on a virtual clock, a per-port state machine and its validation.

use crate::error::{Result, err};
use crate::signal::{Audio, SignalState, VrrKind};
use std::collections::BTreeMap;

/// Which counter an entry waits on (the same two clocks as `emu.events/1`).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Clock {
    /// Virtual ticks of the application.
    Ticks,
    /// Executed instructions.
    Insns,
}

impl Clock {
    /// The word used in files.
    #[must_use]
    pub const fn word(self) -> &'static str {
        match self {
            Self::Ticks => "ticks",
            Self::Insns => "insns",
        }
    }
}

/// One verb with its arguments. The fields are the verb's arguments of the same names in the file format
/// (`port`, `signal`, `gap`, `preset`, `what`, `blocks`, `payload`, `host`, `attach`, `audio`, `hz`).
#[allow(missing_docs)]
#[derive(Clone, Debug, PartialEq)]
pub enum Action {
    /// A cable and a signal appear (on a blanked port: the lock comes back with the same signal).
    Plug { port: String, signal: String },
    /// The cable goes away.
    Unplug { port: String },
    /// The signal changes without a cable event.
    Mode { port: String, signal: String },
    /// The signal is lost, the cable stays (lock lost, video not valid).
    Blank { port: String },
    /// Unplug, then plug the same signal after `gap` counts of the entry's clock.
    Hotplug { port: String, gap: u64 },
    /// The sink must serve another synthetic EDID preset; with `pulse`, the hot-plug line is pulsed low for that many counts.
    EdidChange { port: String, preset: String, pulse: Option<u64> },
    /// The host reads EDID blocks (S5; no effect in this phase).
    HostRead { port: String, what: String, blocks: Vec<u8> },
    /// A DDC/CI message from the host (emulator `DdcHost` only).
    Ddc { port: String, payload: Vec<u8> },
    /// A USB upstream host attaches or detaches.
    Usb { host: char, attach: bool },
    /// The audio of the signal changes.
    Audio { port: String, audio: Audio },
    /// The refresh moves inside the VRR range.
    VrrRate { port: String, hz: f64 },
}

impl Action {
    /// The verb word.
    #[must_use]
    pub const fn verb(&self) -> &'static str {
        match self {
            Self::Plug { .. } => "plug",
            Self::Unplug { .. } => "unplug",
            Self::Mode { .. } => "mode",
            Self::Blank { .. } => "blank",
            Self::Hotplug { .. } => "hotplug",
            Self::EdidChange { .. } => "edid_change",
            Self::HostRead { .. } => "host_read",
            Self::Ddc { .. } => "ddc",
            Self::Usb { .. } => "usb",
            Self::Audio { .. } => "audio",
            Self::VrrRate { .. } => "vrr_rate",
        }
    }

    /// The port the verb acts on (`None` for `usb`).
    #[must_use]
    pub fn port(&self) -> Option<&str> {
        match self {
            Self::Usb { .. } => None,
            Self::Plug { port, .. }
            | Self::Unplug { port }
            | Self::Mode { port, .. }
            | Self::Blank { port }
            | Self::Hotplug { port, .. }
            | Self::EdidChange { port, .. }
            | Self::HostRead { port, .. }
            | Self::Ddc { port, .. }
            | Self::Audio { port, .. }
            | Self::VrrRate { port, .. } => Some(port),
        }
    }
}

/// One timeline entry.
#[derive(Clone, Debug, PartialEq)]
pub struct Entry {
    /// Counter.
    pub clock: Clock,
    /// Count since the attach.
    pub at: u64,
    /// The verb.
    pub action: Action,
    /// Position in the file (for error paths).
    pub index: usize,
}

/// What a port shows at a time.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum PortState {
    /// No cable.
    Unplugged,
    /// A cable with a named signal; `blanked` is "signal lost, cable stays".
    Plugged {
        /// Signal name.
        signal: String,
        /// Lock lost.
        blanked: bool,
    },
}

/// A checked timeline: the entries as written, and the same with every `hotplug` expanded, both in firing order.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Timeline {
    entries: Vec<Entry>,
    resolved: Vec<Entry>,
}

fn order(v: &mut [Entry]) {
    v.sort_by_key(|e| (e.clock, e.at));
}

impl Timeline {
    /// Checks `entries` against the named `signals` and expands the hot-plugs.
    ///
    /// # Errors
    /// An unknown signal, a verb that does not fit the port's state at that time (unplug of an unplugged port, a mode
    /// change while blanked, a VRR rate outside the signal's range), one port driven from both clocks.
    pub fn new(mut entries: Vec<Entry>, signals: &BTreeMap<String, SignalState>) -> Result<Self> {
        order(&mut entries);
        let resolved = expand(&entries)?;
        let mut sim = Sim::default();
        for e in &resolved {
            sim.apply(e, signals)?;
        }
        Ok(Self { entries, resolved })
    }

    /// The entries as written.
    #[must_use]
    pub fn entries(&self) -> &[Entry] {
        &self.entries
    }

    /// The entries with hot-plugs expanded to an unplug and a plug.
    #[must_use]
    pub fn resolved(&self) -> &[Entry] {
        &self.resolved
    }

    /// The port states after every resolved entry of `clock` at or before `t`.
    #[must_use]
    pub fn states_at(
        &self,
        clock: Clock,
        t: u64,
        signals: &BTreeMap<String, SignalState>,
    ) -> BTreeMap<String, PortState> {
        let mut sim = Sim::default();
        for e in self.resolved.iter().filter(|e| e.clock == clock && e.at <= t) {
            let _ = sim.apply(e, signals); // validated in `new`
        }
        sim.ports
    }
}

/// Replaces every `hotplug` with an unplug at `at` and a plug of the signal then on the port at `at + gap`.
fn expand(entries: &[Entry]) -> Result<Vec<Entry>> {
    let mut on_port: BTreeMap<&str, Option<&str>> = BTreeMap::new();
    let mut out = Vec::new();
    for e in entries {
        match &e.action {
            Action::Plug { port, signal } | Action::Mode { port, signal } => {
                on_port.insert(port, Some(signal));
            }
            Action::Unplug { port } => {
                on_port.insert(port, None);
            }
            Action::Hotplug { port, gap } => {
                let signal = on_port.get(port.as_str()).copied().flatten().ok_or_else(|| {
                    err(
                        format!("$.timeline[{}]", e.index),
                        format!("hotplug of port {port:?}, which has no signal at that time"),
                    )
                })?;
                out.push(Entry { action: Action::Unplug { port: port.clone() }, ..e.clone() });
                let plug = Action::Plug { port: port.clone(), signal: signal.to_owned() };
                out.push(Entry { at: e.at + gap, action: plug, ..e.clone() });
                continue;
            }
            _ => {}
        }
        out.push(e.clone());
    }
    order(&mut out);
    Ok(out)
}

#[derive(Default)]
struct Sim {
    ports: BTreeMap<String, PortState>,
    clock_of: BTreeMap<String, Clock>,
    usb: BTreeMap<char, bool>,
}

impl Sim {
    fn apply(&mut self, e: &Entry, signals: &BTreeMap<String, SignalState>) -> Result<()> {
        let path = format!("$.timeline[{}]", e.index);
        let verb = e.action.verb();
        if let Some(port) = e.action.port()
            && *self.clock_of.entry(port.to_owned()).or_insert(e.clock) != e.clock
        {
            return Err(err(&path, format!("port {port:?} is driven from two clocks (ticks and insns)")));
        }
        let state = e.action.port().map(|p| self.ports.get(p).cloned().unwrap_or(PortState::Unplugged));
        let known = |s: &str| signals.get(s).ok_or_else(|| err(&path, format!("unknown signal {s:?}")));
        let wrong = |why: &str| Err(err(&path, format!("{verb}: {why}")));
        match (&e.action, state) {
            (Action::Plug { port, signal }, Some(st)) => {
                known(signal)?;
                match st {
                    PortState::Plugged { signal: on, blanked: true } if on == *signal => {}
                    PortState::Plugged { blanked: true, .. } => {
                        return wrong("a blanked port comes back with the signal it carried (use mode)");
                    }
                    PortState::Plugged { .. } => return wrong("the port is already plugged (use mode)"),
                    PortState::Unplugged => {}
                }
                self.ports.insert(port.clone(), PortState::Plugged { signal: signal.clone(), blanked: false });
            }
            (Action::Unplug { port }, Some(PortState::Plugged { .. })) => {
                self.ports.insert(port.clone(), PortState::Unplugged);
            }
            (Action::Mode { port, signal }, Some(PortState::Plugged { blanked: false, .. })) => {
                known(signal)?;
                self.ports.insert(port.clone(), PortState::Plugged { signal: signal.clone(), blanked: false });
            }
            (Action::Blank { port }, Some(PortState::Plugged { signal, blanked: false })) => {
                self.ports.insert(port.clone(), PortState::Plugged { signal, blanked: true });
            }
            (Action::VrrRate { hz, .. }, Some(PortState::Plugged { signal, blanked: false })) => {
                let v = known(&signal)?.vrr;
                if v.kind == VrrKind::None || *hz < v.min_hz || *hz > v.max_hz {
                    return wrong(&format!("{hz} Hz is outside the VRR range of signal {signal:?}"));
                }
            }
            (Action::Ddc { .. } | Action::HostRead { .. } | Action::Audio { .. }, Some(PortState::Plugged { .. }))
            | (Action::EdidChange { .. }, Some(_)) => {}
            (Action::Usb { host, attach }, None) => {
                if self.usb.insert(*host, *attach).unwrap_or(false) == *attach {
                    return wrong(&format!("host {host} is already {}", if *attach { "attached" } else { "detached" }));
                }
            }
            (Action::Hotplug { .. }, _) => return wrong("not expanded"),
            (_, Some(PortState::Unplugged)) => return wrong("the port has no cable at that time"),
            _ => return wrong("the port is blanked or not in a state this verb needs"),
        }
        Ok(())
    }
}

/// True if a DDC/CI message is a read of the standard chain whatever the board (Get VCP `0x01`, timing report `0x07`,
/// capabilities `0xF3`); the board aware classification is [`crate::classify`].
#[must_use]
pub fn is_read_message(payload: &[u8]) -> bool {
    crate::ddc_class::classify("", payload).kind == crate::ddc_class::DdcKind::Read
}
