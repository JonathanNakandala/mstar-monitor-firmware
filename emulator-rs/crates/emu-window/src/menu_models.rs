//! The menu entries of the opt-in models: the settings profile (File), the engine picture (View), the findings and
//! the board events (Debug).

use crate::menu::Item;
use std::path::PathBuf;

/// What these entries depend on.
#[allow(clippy::struct_excessive_bools)]
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ModelMenu {
    /// Profiles offered.
    pub profiles: Vec<PathBuf>,
    /// The one in use.
    pub profile: Option<PathBuf>,
    /// The board takes profiles.
    pub profile_ok: bool,
    /// The engine was attached at power-on.
    pub has_engine: bool,
    /// Its picture is shown.
    pub engine_on: bool,
    /// The findings panel is open.
    pub findings_on: bool,
    /// Board events other than keys and sources.
    pub events: Vec<String>,
}

impl ModelMenu {
    pub(crate) fn profile_item(&self, can_switch: bool) -> Item {
        let on = can_switch && self.profile_ok;
        let mut kids = vec![Item::new("profile:", "Firmware Defaults").on(on).mark(self.profile.is_none())];
        kids.extend(self.profiles.iter().map(|p| {
            let name = p.file_stem().map_or_else(|| p.display().to_string(), |s| s.to_string_lossy().into_owned());
            Item::new(&format!("profile:{}", p.display()), &name).on(on).mark(self.profile.as_ref() == Some(p))
        }));
        Item::sub("Settings Profile (Dell, reboots)", kids)
    }

    pub(crate) fn engine_item(&self) -> Item {
        let label = if self.has_engine { "2D Engine Picture" } else { "2D Engine Picture (--gfx-view)" };
        let mut i = Item::new("engine", label).on(self.has_engine).mark(self.engine_on);
        i.shortcut = Some("E");
        i
    }

    pub(crate) fn debug_items(&self) -> Vec<Item> {
        let mut findings = Item::new("findings", "Model Findings").mark(self.findings_on);
        findings.shortcut = Some("I");
        let mut out = vec![Item::sep(), findings];
        if !self.events.is_empty() {
            let kids = self.events.iter().map(|e| Item::new(&format!("event:{e}"), e)).collect();
            out.push(Item::sub("Post Board Event", kids));
        }
        out
    }
}
