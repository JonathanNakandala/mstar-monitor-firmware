//! An offline key simulator over the decoded structures: which window the focus moves to when a virtual key is pressed.
//! It mirrors the default procedure's order (key array first, navigation array when nothing handled an arrow), reads
//! action effects from an explicit [`ActionModel`] and reports every action it cannot resolve instead of guessing.

use super::windows::{KeyMapModel, NO_WINDOW};
use std::collections::{BTreeMap, BTreeSet};

/// What the simulator knows about action ids: which ones move focus along a navigation slot, which close the menu.
/// Everything else is unresolved (the effect lives in the page executor's code, not in data).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ActionModel {
    nav: BTreeMap<u16, u8>,
    close: BTreeSet<u16>,
}

impl ActionModel {
    /// The Dell reading of the earlier code notes [prior C, executor cases]: global actions 3..=6 move focus along the
    /// slot 0..=3; the main-menu executor treats 0x2a8 and 0x2af as slot 0 and 0x2a9 and 0x2b0 as slot 1; action 1 closes.
    #[must_use]
    pub fn dell_prior() -> Self {
        let nav =
            [(3, 0), (4, 1), (5, 2), (6, 3), (0x2a8, 0), (0x2a9, 1), (0x2af, 0), (0x2b0, 1)].into_iter().collect();
        Self { nav, close: BTreeSet::from([1]) }
    }

    /// The slot an action moves focus along.
    #[must_use]
    pub fn slot(&self, action: u16) -> Option<u8> {
        self.nav.get(&action).copied()
    }

    /// True when the action closes the menu.
    #[must_use]
    pub fn closes(&self, action: u16) -> bool {
        self.close.contains(&action)
    }
}

/// The arrow virtual keys and their navigation slot when no key-array entry handles them.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DirVks(BTreeMap<u8, u8>);

impl DirVks {
    /// The values the default procedure compares against: 14 up, 18 down, 19 left, 21 right [prior C, code read].
    #[must_use]
    pub fn dell() -> Self {
        Self([(14, 0), (18, 1), (19, 2), (21, 3)].into_iter().collect())
    }

    /// Learns the up and down virtual keys from the data: the vk whose entries carry a slot-0 (or slot-1) action in
    /// most of the arrays that have one. Left and right have no such action in the Dell data and are not inferred.
    #[must_use]
    pub fn infer(model: &KeyMapModel, am: &ActionModel) -> Self {
        let mut votes: BTreeMap<(u8, u8), usize> = BTreeMap::new();
        for e in model.key_arrays.values().flatten() {
            if let Some(slot) = am.slot(e.action).filter(|s| *s < 2) {
                *votes.entry((slot, e.vk)).or_insert(0) += 1;
            }
        }
        let best =
            |slot: u8| votes.iter().filter(|((s, _), _)| *s == slot).max_by_key(|(_, n)| **n).map(|((_, vk), _)| *vk);
        Self(best(0).map(|v| (v, 0)).into_iter().chain(best(1).map(|v| (v, 1))).collect())
    }

    /// The slot of an arrow virtual key.
    #[must_use]
    pub fn slot(&self, vk: u8) -> Option<u8> {
        self.0.get(&vk).copied()
    }
}

/// The result of one key press on the focused window.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    /// Focus moves to this window.
    Moved(u16),
    /// A navigation was requested but the window has no navigation array or the slot is the no-window id.
    Stayed,
    /// The key's action closes the menu (the page goes away).
    Closes,
    /// The key's action is not a navigation action: its effect needs the page executor (the action id is reported).
    Unresolved(u16),
    /// No window has focus.
    NoWindow,
    /// The key has no entry and is not an arrow.
    Ignored,
}

fn nav_move(model: &KeyMapModel, page: usize, focus: u16, slot: u8) -> Outcome {
    let nav = model.page(page).and_then(|p| p.nav.get(usize::from(focus)).copied().flatten());
    match nav.and_then(|n| n.get(usize::from(slot)).copied()) {
        Some(t) if t != NO_WINDOW => Outcome::Moved(t),
        _ => Outcome::Stayed,
    }
}

/// One key press: the entries of the focused window's key array with this virtual key run in order (the first that
/// navigates or closes decides); with no entry at all an arrow follows the navigation array.
#[must_use]
pub fn press(model: &KeyMapModel, am: &ActionModel, dirs: &DirVks, page: usize, focus: u16, vk: u8) -> Outcome {
    if focus == NO_WINDOW {
        return Outcome::NoWindow;
    }
    let hits: Vec<u16> =
        model.keys_of(page, focus).unwrap_or(&[]).iter().filter(|e| e.vk == vk).map(|e| e.action).collect();
    for a in &hits {
        if let Some(slot) = am.slot(*a) {
            return nav_move(model, page, focus, slot);
        }
        if am.closes(*a) {
            return Outcome::Closes;
        }
    }
    match (hits.first(), dirs.slot(vk)) {
        (Some(a), _) => Outcome::Unresolved(*a),
        (None, Some(slot)) => nav_move(model, page, focus, slot),
        (None, None) => Outcome::Ignored,
    }
}

/// Navigation slots whose target from `before` is `after`: which direction explains an observed focus move.
#[must_use]
pub fn explaining_slots(model: &KeyMapModel, page: usize, before: u16, after: u16) -> Vec<u8> {
    let nav = model.page(page).and_then(|p| p.nav.get(usize::from(before)).copied().flatten());
    nav.map(|n| (0u8..4).filter(|s| n.get(usize::from(*s)) == Some(&after)).collect()).unwrap_or_default()
}
