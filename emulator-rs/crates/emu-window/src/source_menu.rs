//! The `Source` menu: per port of the board's source map the presets and the verbs, greyed where the port
//! cannot, then the source files to open. Plain data for [`crate::menu::MenuTree`].

use crate::menu::{Item, Menu};
use crate::source_panel::{PRESETS, Panel, Signal, Verb};
use std::path::PathBuf;

/// One item of a port: the id's last part, the label, whether it can be chosen, and a check mark for presets.
#[derive(Clone, Debug, PartialEq, Eq)]
struct Choice {
    id: String,
    label: String,
    enabled: bool,
    checked: Option<bool>,
}

/// One port.
#[derive(Clone, Debug, PartialEq, Eq)]
struct Port {
    name: String,
    status: &'static str,
    /// The port has source events.
    served: bool,
    choices: Vec<Choice>,
}

/// What the Source menu shows.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SourceMenu {
    /// `None`: the board has no source map.
    ports: Option<Vec<Port>>,
    files: Vec<PathBuf>,
}

const VERBS: [(&str, &str, Verb); 4] = [
    ("plug", "Plug", Verb::Plug),
    ("unplug", "Unplug", Verb::Unplug),
    ("blank", "Blank (Lose Signal)", Verb::Blank),
    ("hotplug", "Hotplug", Verb::Hotplug),
];

/// The verb an id's last part stands for.
#[must_use]
pub fn verb_of(id: &str) -> Option<Verb> {
    if let Some(p) = id.strip_prefix("preset=") {
        return Some(Verb::Preset(p.to_owned()));
    }
    VERBS.iter().find(|v| v.0 == id).map(|v| v.2.clone())
}

impl SourceMenu {
    /// The menu of `panel` at tick `now`; a halted machine greys every verb.
    #[must_use]
    pub fn of(panel: &Panel, files: &[PathBuf], now: u32, halted: bool) -> Self {
        let plugged = panel.ports(now);
        let ports = panel.map().map(|m| {
            let port = |(name, pm): (&String, &emu_source::PortMap)| {
                let can = |v: &Verb| !halted && panel.refusal(name, v, now).is_none();
                let on = plugged.get(name).map(|p| &p.signal);
                let preset = |(id, label): &(&str, &str)| Choice {
                    id: format!("preset={id}"),
                    label: (*label).to_owned(),
                    enabled: can(&Verb::Preset((*id).to_owned())),
                    checked: Some(on == Some(&Signal::Preset((*id).to_owned()))),
                };
                let verb = |(id, label, v): &(&str, &str, Verb)| Choice {
                    id: (*id).to_owned(),
                    label: (*label).to_owned(),
                    enabled: can(v),
                    checked: None,
                };
                let choices = PRESETS.iter().map(preset).chain(VERBS.iter().map(verb)).collect();
                Port { name: name.clone(), status: pm.status.word(), served: pm.source.is_some(), choices }
            };
            m.ports.iter().map(port).collect()
        });
        Self { ports, files: files.to_vec() }
    }

    /// The menu.
    #[must_use]
    pub(crate) fn menu(&self) -> Menu {
        let mut items = Vec::new();
        match &self.ports {
            None => items.push(Item::new("", "(no source map for this board)").on(false)),
            Some(ports) => {
                for p in ports {
                    let title = format!("{} ({})", p.name.to_uppercase(), p.status);
                    if !p.served {
                        items.push(Item::new("", &format!("{title}: no source")).on(false));
                        continue;
                    }
                    let mut kids = Vec::new();
                    for c in &p.choices {
                        if c.id == VERBS[0].0 {
                            kids.push(Item::sep());
                        }
                        let id = format!("src:{}:{}", p.name, c.id);
                        let item = Item::new(&id, &c.label).on(c.enabled);
                        kids.push(match c.checked {
                            Some(mark) => item.mark(mark),
                            None => item,
                        });
                    }
                    items.push(Item::sub(&title, kids));
                }
                items.push(Item::sep());
                let mut files: Vec<Item> = self
                    .files
                    .iter()
                    .map(|f| {
                        let name = f.file_name().map_or_else(String::new, |n| n.to_string_lossy().into_owned());
                        Item::new(&format!("srcfile:{}", f.display()), &name)
                    })
                    .collect();
                if files.is_empty() {
                    files.push(Item::new("", "(none in .mstarfw/sources)").on(false));
                }
                items.push(Item::sub("Open Source File", files));
            }
        }
        Menu { title: "Source", items }
    }
}
