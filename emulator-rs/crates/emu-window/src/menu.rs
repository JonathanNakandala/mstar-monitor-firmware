//! The menu as plain data: [`MenuTree::build`] turns what the loop knows ([`MenuState`]) into menus, items, shortcuts and
//! enabled and checked flags; a backend only draws it (the in-window menu, [`crate::menu_draw`]) or maps it onto a native menu
//! bar, and sends back an item id, which [`command`] turns into a [`Command`]. Nothing here draws or touches a window.

use crate::command::{Command, Speed, Zoom};
use crate::library::Candidate;
use crate::menu_models::ModelMenu;
use crate::scale::{ScaleMode, ViewScale};
use crate::source_menu::{SourceMenu, verb_of};
use crate::state::SLOTS;
use std::path::PathBuf;

/// What the menu depends on (one flag per greyed item: the flags are the point).
#[allow(clippy::struct_excessive_bools)]
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct MenuState {
    /// Virtual time is stopped by the user.
    pub paused: bool,
    /// The machine stopped on an error.
    pub halted: bool,
    /// The current save slot (1 to 9).
    pub slot: u8,
    /// Slots that have a file.
    pub filled: Vec<u8>,
    /// There is an automatic checkpoint to go back to.
    pub can_rewind: bool,
    /// There is a start state to reset to.
    pub can_reset: bool,
    /// A report was written.
    pub has_report: bool,
    /// The current speed.
    pub speed: Speed,
    /// The images of the firmware folder.
    pub library: Vec<Candidate>,
    /// The image running now.
    pub current: Option<PathBuf>,
    /// The backend can load another image.
    pub can_switch: bool,
    /// How the picture is scaled.
    pub scale: ViewScale,
    /// The sources of the board's ports.
    pub sources: SourceMenu,
    /// The opt-in models.
    pub models: ModelMenu,
}

/// One entry of a menu.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Item {
    /// What [`command`] takes back (empty for a separator or a note).
    pub id: String,
    /// The text.
    pub label: String,
    /// The key that does the same, for display.
    pub shortcut: Option<&'static str>,
    /// Can be chosen now.
    pub enabled: bool,
    /// A check or radio mark, if the item has one.
    pub checked: Option<bool>,
    /// A submenu's items.
    pub children: Vec<Item>,
    /// A dividing line.
    pub separator: bool,
}

/// A titled list of items.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Menu {
    /// Title in the bar.
    pub title: &'static str,
    /// Items, top to bottom.
    pub items: Vec<Item>,
}

/// All menus, left to right.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct MenuTree {
    /// The menus.
    pub menus: Vec<Menu>,
}

impl Item {
    pub(crate) fn new(id: &str, label: &str) -> Self {
        Self {
            id: id.into(),
            label: label.into(),
            shortcut: None,
            enabled: true,
            checked: None,
            children: Vec::new(),
            separator: false,
        }
    }

    fn key(mut self, s: &'static str) -> Self {
        self.shortcut = Some(s);
        self
    }

    pub(crate) fn on(mut self, enabled: bool) -> Self {
        self.enabled = enabled;
        self
    }

    pub(crate) fn mark(mut self, c: bool) -> Self {
        self.checked = Some(c);
        self
    }

    pub(crate) fn sub(label: &str, children: Vec<Item>) -> Self {
        Self { children, ..Self::new("", label) }
    }

    /// A dividing line.
    #[must_use]
    pub fn sep() -> Self {
        Self { separator: true, enabled: false, ..Self::new("", "") }
    }

    /// Every item below this one, this one first.
    pub fn walk<'a>(&'a self, out: &mut Vec<&'a Item>) {
        out.push(self);
        self.children.iter().for_each(|c| c.walk(out));
    }
}

fn firmware(s: &MenuState) -> Item {
    let mut kids: Vec<Item> = s
        .library
        .iter()
        .map(|c| {
            let id = format!("fw:{}", c.path.display());
            Item::new(&id, &c.label()).on(c.runnable && s.can_switch).mark(s.current.as_ref() == Some(&c.path))
        })
        .collect();
    if kids.is_empty() {
        kids.push(Item::new("", "(no images found)").on(false));
    }
    kids.push(Item::sep());
    kids.push(Item::new("rescan", "Rescan Folder").on(s.can_switch));
    Item::sub("Select Firmware Image", kids)
}

fn emulation(s: &MenuState) -> Menu {
    let pause = if s.paused { "Resume" } else { "Pause" };
    let steps = (0..3).map(|i| {
        let n = [1u32, 10, 100][i];
        let label = if n == 1 { "1 Redraw".to_owned() } else { format!("{n} Redraws") };
        Item::new(&format!("step:{n}"), &label).on(s.paused && !s.halted)
    });
    let speeds = Speed::ALL
        .iter()
        .enumerate()
        .map(|(i, v)| Item::new(&format!("speed:{i}"), v.label()).mark(*v == s.speed))
        .collect();
    Menu {
        title: "Emulation",
        items: vec![
            Item::new("pause", pause).key("T"),
            Item::sub("Step", steps.collect()),
            Item::sub("Speed", speeds),
            Item::new("reset", "Reset").on(s.can_reset),
        ],
    }
}

fn states(s: &MenuState) -> Menu {
    let n = SLOTS;
    let save = (1..=n).map(|i| Item::new(&format!("save:{i}"), &format!("Slot {i}")).on(!s.halted).mark(s.slot == i));
    let load = (1..=n)
        .map(|i| Item::new(&format!("load:{i}"), &format!("Slot {i}")).on(s.filled.contains(&i)).mark(s.slot == i));
    Menu {
        title: "State",
        items: vec![
            Item::sub("Save to Slot", save.collect()).key("F5 (current)"),
            Item::sub("Load from Slot", load.collect()).key("F9 (current)"),
            Item::new("rewind", "Rewind").key("R").on(s.can_rewind),
        ],
    }
}

fn view(s: &MenuState) -> Menu {
    let zoom = |n: u8| Item::new(&format!("zoom:{n}"), &format!("{n}x")).mark(s.scale.mode == ScaleMode::Zoom(n));
    Menu {
        title: "View",
        items: vec![
            zoom(1).key("(1 point per pixel)"),
            zoom(2),
            zoom(3),
            Item::new("zoom:fit", "Fit to Window").key("0").mark(s.scale.mode == ScaleMode::Fit),
            Item::sep(),
            Item::new("zoom:in", "Zoom In").key("+"),
            Item::new("zoom:out", "Zoom Out").key("-"),
            Item::sep(),
            Item::new("smooth", "Smooth Scaling").key("Z").mark(s.scale.smooth),
            s.models.engine_item(),
        ],
    }
}

impl MenuTree {
    /// The menus for `s`.
    #[must_use]
    pub fn build(s: &MenuState) -> Self {
        let file = Menu {
            title: "File",
            items: vec![
                firmware(s),
                s.models.profile_item(s.can_switch),
                Item::new("shot", "Screenshot").key("F12"),
                Item::sep(),
                Item::new("quit", "Quit"),
            ],
        };
        let mut debug = Menu {
            title: "Debug",
            items: vec![
                Item::new("report", "Write Flight Recorder Report").key("F8"),
                Item::new("showreport", "Show Last Report").on(s.has_report),
            ],
        };
        debug.items.extend(s.models.debug_items());
        let help = Menu { title: "Help", items: vec![Item::new("help", "Keys").key("H")] };
        Self { menus: vec![file, emulation(s), states(s), view(s), s.sources.menu(), debug, help] }
    }

    /// The item with this id.
    #[must_use]
    pub fn find(&self, id: &str) -> Option<&Item> {
        let mut all = Vec::new();
        self.menus.iter().flat_map(|m| &m.items).for_each(|i| i.walk(&mut all));
        all.into_iter().find(|i| !i.id.is_empty() && i.id == id)
    }
}

/// The command an item id stands for.
#[must_use]
pub fn command(id: &str) -> Option<Command> {
    let num = |p: &str| id.strip_prefix(p).and_then(|n| n.parse::<u32>().ok());
    Some(match id {
        "pause" => Command::TogglePause,
        "reset" => Command::Reset,
        "rewind" => Command::Rewind,
        "shot" => Command::Screenshot,
        "report" => Command::WriteReport,
        "showreport" => Command::ShowReport,
        "rescan" => Command::Rescan,
        "help" => Command::Help,
        "quit" => Command::Quit,
        "smooth" => Command::Smooth,
        "engine" => Command::ToggleEngine,
        "findings" => Command::ToggleFindings,
        "zoom:fit" => Command::Zoom(Zoom::Fit),
        "zoom:in" => Command::Zoom(Zoom::In),
        "zoom:out" => Command::Zoom(Zoom::Out),
        _ => {
            if let Some(p) = id.strip_prefix("srcfile:") {
                return Some(Command::OpenSource(PathBuf::from(p)));
            }
            if let Some((port, verb)) = id.strip_prefix("src:").and_then(|r| r.split_once(':')) {
                return Some(Command::Source { port: port.to_owned(), verb: verb_of(verb)? });
            }
            if let Some(e) = id.strip_prefix("event:") {
                return Some(Command::PostEvent(e.to_owned()));
            }
            if let Some(p) = id.strip_prefix("profile:") {
                return Some(Command::SelectProfile((!p.is_empty()).then(|| PathBuf::from(p))));
            }
            if let Some(p) = id.strip_prefix("fw:") {
                return Some(Command::SelectFirmware(PathBuf::from(p)));
            }
            let slot = |p: &str| num(p).and_then(|n| u8::try_from(n).ok()).filter(|n| (1..=SLOTS).contains(n));
            if let Some(n) = slot("save:") {
                Command::SaveSlot(Some(n))
            } else if let Some(n) = slot("load:") {
                Command::LoadSlot(Some(n))
            } else if let Some(n) = num("zoom:") {
                Command::Zoom(Zoom::Times(u8::try_from(n).ok()?))
            } else if let Some(n) = num("step:") {
                Command::Step(n)
            } else {
                Command::Speed(*Speed::ALL.get(num("speed:")? as usize)?)
            }
        }
    })
}
