//! The focus graph per page and the structural checks of the design note (pointers resolve, ids in range, key arrays
//! end before the next array, the default focus has a navigation array).

use super::windows::{KeyMapModel, NO_WINDOW, PageModel};

/// Direction slots in navigation-array order.
pub const SLOTS: [&str; 4] = ["up", "down", "left", "right"];

/// Counts for one page's focus graph (nodes are windows with a navigation array).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct GraphStats {
    /// Windows on the page.
    pub windows: usize,
    /// Windows with a navigation array.
    pub nodes: usize,
    /// Edges to another window, per slot.
    pub edges: [usize; 4],
    /// Self references (a clamp), per slot.
    pub clamps: [usize; 4],
    /// Down edges `a -> b` whose partner has an up edge `b -> a` (a ring or chain link).
    pub back_linked: usize,
    /// Window ids reached by at least one edge.
    pub reached: usize,
}

/// The graph counts of `page`.
#[must_use]
pub fn stats(page: &PageModel) -> GraphStats {
    let mut s = GraphStats { windows: page.windows.len(), ..GraphStats::default() };
    let mut reached = std::collections::BTreeSet::new();
    for (id, nav) in page.nav.iter().enumerate() {
        let Some(nav) = nav else { continue };
        s.nodes += 1;
        for (slot, t) in nav.iter().enumerate() {
            let (Some(e), Some(c)) = (s.edges.get_mut(slot), s.clamps.get_mut(slot)) else { continue };
            if usize::from(*t) == id {
                *c += 1;
            } else if *t != NO_WINDOW {
                *e += 1;
                reached.insert(*t);
            }
        }
        let down = nav[1];
        if usize::from(down) != id
            && page.nav.get(usize::from(down)).copied().flatten().is_some_and(|n| usize::from(n[0]) == id)
        {
            s.back_linked += 1;
        }
    }
    s.reached = reached.len();
    s
}

/// Failures of the structural checks, as counts (all zero = the structures are self-consistent).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Checks {
    /// Windows whose record failed to parse or whose pointers leave the image.
    pub bad_windows: usize,
    /// Navigation ids at or above the window count (other than the no-window id).
    pub nav_out_of_range: usize,
    /// Navigation pointers that do not hold four readable ids.
    pub nav_unreadable: usize,
    /// Key arrays without a terminator inside the image.
    pub key_unterminated: usize,
    /// Key arrays that run into the next array's first word.
    pub key_overlaps: usize,
    /// Pages whose default focus names a window without a navigation array (0 default = none requested).
    pub default_focus_no_nav: usize,
    /// Window lists that overlap the next page's list.
    pub list_overlaps: usize,
    /// Key words with stray bits outside the vk and action fields.
    pub stray_key_bits: usize,
}

impl Checks {
    /// True when every count is zero.
    #[must_use]
    pub fn clean(&self) -> bool {
        *self == Self::default()
    }
}

/// Runs the checks over a decoded model.
#[must_use]
pub fn check(model: &KeyMapModel) -> Checks {
    let mut c = Checks { bad_windows: model.bad_windows, stray_key_bits: model.stray_key_bits, ..Checks::default() };
    for page in &model.pages {
        let n = page.windows.len();
        for (w, nav) in page.windows.iter().zip(&page.nav) {
            match nav {
                None if w.nav_ptr != 0 => c.nav_unreadable += 1,
                Some(ids) => {
                    c.nav_out_of_range += ids.iter().filter(|i| **i != NO_WINDOW && usize::from(**i) >= n).count();
                }
                None => {}
            }
            if w.key_ptr != 0 && !model.key_arrays.contains_key(&w.key_ptr) {
                c.key_unterminated += 1;
            }
        }
        if page.default_focus != 0 && page.nav.get(usize::from(page.default_focus)).copied().flatten().is_none() {
            c.default_focus_no_nav += 1;
        }
    }
    let starts: Vec<u32> = model.key_arrays.keys().copied().collect();
    for (i, (addr, ev)) in model.key_arrays.iter().enumerate() {
        let end = addr + 4 * (ev.len() as u32 + 1);
        c.key_overlaps += usize::from(starts.get(i + 1).is_some_and(|next| *next < end));
    }
    let mut lists: Vec<(u32, usize)> = model.pages.iter().map(|p| (p.list, p.windows.len())).collect();
    lists.sort_unstable();
    c.list_overlaps =
        lists.iter().zip(lists.iter().skip(1)).filter(|(a, b)| a.0 + a.1 as u32 * model.stride() > b.0).count();
    c
}
