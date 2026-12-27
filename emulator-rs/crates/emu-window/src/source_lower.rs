//! A menu verb as an `emu.source/1` timeline (the ports as they are, then the verb) lowered by `emu-source`.

use crate::source_panel::{Lowering, Panel, Plugged};
use crate::source_signal::{DEFAULT_PRESET, HOTPLUG_GAP, Signal, Verb, preset_signal};
use emu_source::{
    Action, Clock, Device, DpLink, DpRate, Entry, Link, PortClass, PortMap, SignalState, SourceFile, Timeline,
    lower_events,
};
use std::collections::BTreeMap;

fn link_of(pm: &PortMap) -> Link {
    match pm.class {
        PortClass::Dp => Link::Dp,
        PortClass::Hdmi => Link::Hdmi,
    }
}

impl Panel {
    fn signal_state(&self, s: &Signal) -> Option<SignalState> {
        match s {
            Signal::Preset(id) => preset_signal(id),
            Signal::File(name) => self.opened.as_ref()?.file.signals.get(name).cloned(),
        }
    }

    fn dp_link(&self, port: &str) -> DpLink {
        let from_file = self.opened.as_ref().and_then(|o| o.file.device_on(port)).map(|d| d.dp);
        from_file.unwrap_or(DpLink { rate: DpRate::Hbr2, lanes: 4 })
    }

    /// The source file that sets `ports` up at tick 0 and then does `verb` on `port`.
    fn timeline(&self, ports: &BTreeMap<String, Plugged>, port: &str, verb: &Verb) -> Result<SourceFile, String> {
        let map = self.map.as_ref().ok_or("no source map for this board")?;
        let mut devices = BTreeMap::new();
        let mut on = BTreeMap::new();
        let mut signals = BTreeMap::new();
        let mut entries: Vec<Entry> = Vec::new();
        let add = |entries: &mut Vec<Entry>, action| {
            let index = entries.len();
            entries.push(Entry { clock: Clock::Ticks, at: 0, action, index });
        };
        let names: Vec<&str> = ports.keys().map(String::as_str).chain([port]).collect();
        for name in names {
            let pm = map.ports.get(name).ok_or_else(|| format!("no port {name}"))?;
            let kind = "pc".to_owned();
            let device = Device { kind, link: link_of(pm), dp: self.dp_link(name), edid_read: false, protected: false };
            devices.insert(name.to_owned(), device);
            on.insert(name.to_owned(), name.to_owned());
        }
        for (name, p) in ports {
            let state = self.signal_state(&p.signal).ok_or("the signal of a plugged port is unknown")?;
            signals.insert(name.clone(), state);
            add(&mut entries, Action::Plug { port: name.clone(), signal: name.clone() });
            if p.blanked {
                add(&mut entries, Action::Blank { port: name.clone() });
            }
        }
        let (port, old) = (port.to_owned(), ports.get(port));
        let new = "new".to_owned();
        match verb {
            Verb::Preset(id) => {
                signals.insert(new.clone(), preset_signal(id).ok_or_else(|| format!("no preset {id}"))?);
                match old {
                    None => add(&mut entries, Action::Plug { port, signal: new }),
                    Some(p) if p.blanked && p.signal == Signal::Preset(id.clone()) => {
                        add(&mut entries, Action::Plug { port: port.clone(), signal: port });
                    }
                    Some(p) if p.blanked => {
                        add(&mut entries, Action::Unplug { port: port.clone() });
                        add(&mut entries, Action::Plug { port, signal: new });
                    }
                    Some(_) => add(&mut entries, Action::Mode { port, signal: new }),
                }
            }
            Verb::Plug if old.is_some() => add(&mut entries, Action::Plug { port: port.clone(), signal: port }),
            Verb::Plug => {
                let last = self.last.get(&port).and_then(|s| self.signal_state(s));
                let state = last.or_else(|| preset_signal(DEFAULT_PRESET)).ok_or("no default preset")?;
                signals.insert(new.clone(), state);
                add(&mut entries, Action::Plug { port, signal: new });
            }
            Verb::Unplug => add(&mut entries, Action::Unplug { port }),
            Verb::Blank => add(&mut entries, Action::Blank { port }),
            Verb::Hotplug => add(&mut entries, Action::Hotplug { port, gap: HOTPLUG_GAP }),
        }
        let timeline = Timeline::new(entries, &signals).map_err(|e| e.to_string())?;
        let board = map.board.clone();
        Ok(SourceFile { board, devices, ports: on, signals, allow_writes: false, timeline, warnings: Vec::new() })
    }

    /// Does `verb` on `port` at tick `now`: the new panel state and the schedule that brings the machine to it.
    ///
    /// # Errors
    /// What the port cannot do ([`Panel::refusal`]) or the lowering refuses (a link too slow, a timing not served).
    pub fn apply(&mut self, port: &str, verb: &Verb, now: u32) -> Result<Lowering, String> {
        if let Some(why) = self.refusal(port, verb, now) {
            return Err(why);
        }
        let map = self.map.clone().ok_or("no source map for this board")?;
        let mut ports = self.ports(now);
        let file = self.timeline(&ports, port, verb)?;
        let mut lowered = lower_events(&file, &map).map_err(|e| e.to_string())?;
        // what happens now is applied before the next instruction runs, not at the next tick
        lowered.events.iter_mut().filter(|e| e.at == 0).for_each(|e| e.clock = emu_source::Clock::Insns);
        let tag = format!("port {port} ");
        let warnings = lowered.warnings.iter().filter(|w| w.contains(&tag)).map(|w| strip(w)).collect();
        match verb {
            Verb::Preset(id) => {
                let signal = Signal::Preset(id.clone());
                ports.insert(port.to_owned(), Plugged { signal, blanked: false });
            }
            Verb::Plug => {
                let fallback = self.last.get(port).cloned();
                let fallback = fallback.unwrap_or_else(|| Signal::Preset(DEFAULT_PRESET.into()));
                let entry = ports.entry(port.to_owned()).or_insert(Plugged { signal: fallback, blanked: false });
                entry.blanked = false;
            }
            Verb::Unplug => {
                ports.remove(port);
            }
            Verb::Blank => ports.get_mut(port).into_iter().for_each(|p| p.blanked = true),
            Verb::Hotplug => {}
        }
        self.keep(ports);
        if let Some(o) = &mut self.opened {
            o.replaying = false;
        }
        Ok(Lowering { schedule: lowered.events_json(&map.board), warnings })
    }
}

/// A lowering warning without its `$.timeline[N]: ` path.
pub(crate) fn strip(w: &str) -> String {
    w.split_once(": ").filter(|(p, _)| p.starts_with("$.")).map_or(w, |(_, rest)| rest).to_owned()
}
