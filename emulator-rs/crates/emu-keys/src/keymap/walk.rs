//! Replays a stored key walk against the decoded structures without running the CPU.

use super::sim::{ActionModel, DirVks, Outcome, press};
use super::windows::{KeyMapModel, NO_WINDOW};

/// One stored step: the physical key (the board's role name), its virtual key and what the run showed afterwards.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Step {
    /// Role name used in the key script.
    pub key: &'static str,
    /// Virtual key assumed for the role [I for `menu`, `exit`, `button1`; the arrows are checked by the replay].
    pub vk: u8,
    /// Focus window after the step in the stored run.
    pub focus: u16,
    /// Page variable after the step in the stored run.
    pub page: u32,
}

const fn s(key: &'static str, vk: u8, focus: u16) -> Step {
    Step { key, vk, focus, page: 1 }
}

/// The stored 18-key Dell walk (`dell_menu_walk.keys`): the focus column of an earlier study and the page column of a
/// run from the cached boot. Before the first key the focus word is 0xFFFF and the page variable 0.
pub const DELL_MENU_WALK: [Step; 18] = [
    s("ok", 36, 3),
    s("ok", 36, 45),
    s("down", 18, 54),
    s("down", 18, 63),
    s("down", 18, 72),
    s("ok", 36, 176),
    s("down", 18, 178),
    s("down", 18, 180),
    s("down", 18, 182),
    s("down", 18, 184),
    s("down", 18, 186),
    s("down", 18, 176),
    s("up", 14, 186),
    s("up", 14, 184),
    s("up", 14, 182),
    s("up", 14, 180),
    s("up", 14, 178),
    s("up", 14, 176),
];

/// How a step compared.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Verdict {
    /// The simulator predicted the stored focus.
    Match,
    /// The simulator predicted another focus.
    Mismatch,
    /// The effect needs the page executor (or there was no focus yet); the stored focus was taken as given.
    Assisted(Outcome),
}

/// The replay of a whole walk.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Replay {
    /// Page id tried.
    pub page: usize,
    /// Per step: the prediction and the verdict.
    pub steps: Vec<(Outcome, Verdict)>,
}

impl Replay {
    /// `(matches, mismatches, assisted)`.
    #[must_use]
    pub fn counts(&self) -> (usize, usize, usize) {
        let n = |f: fn(&Verdict) -> bool| self.steps.iter().filter(|s| f(&s.1)).count();
        (n(|v| *v == Verdict::Match), n(|v| *v == Verdict::Mismatch), n(|v| matches!(v, Verdict::Assisted(_))))
    }
}

/// Replays `steps` on `page`, starting with no focus. An unresolved step takes the stored focus as the next state.
#[must_use]
pub fn replay(model: &KeyMapModel, am: &ActionModel, dirs: &DirVks, page: usize, steps: &[Step]) -> Replay {
    let mut focus = NO_WINDOW;
    let mut out = Vec::new();
    for st in steps {
        let o = press(model, am, dirs, page, focus, st.vk);
        let v = match o {
            Outcome::Moved(t) if t == st.focus => Verdict::Match,
            Outcome::Stayed if focus == st.focus => Verdict::Match,
            Outcome::Moved(_) | Outcome::Stayed => Verdict::Mismatch,
            other => Verdict::Assisted(other),
        };
        out.push((o, v));
        focus = st.focus;
    }
    Replay { page, steps: out }
}

/// The page ids (1..) on which the walk replays with no mismatch, best (most matches) first. The page column of the
/// stored run is then compared with the first of them.
#[must_use]
pub fn consistent_pages(model: &KeyMapModel, am: &ActionModel, dirs: &DirVks, steps: &[Step]) -> Vec<usize> {
    let mut v: Vec<(usize, usize)> = (1..=model.pages.len())
        .map(|p| replay(model, am, dirs, p, steps))
        .filter(|r| r.counts().1 == 0)
        .map(|r| (r.page, r.counts().0))
        .collect();
    v.sort_by_key(|(p, m)| (std::cmp::Reverse(*m), *p));
    v.into_iter().map(|(p, _)| p).collect()
}
