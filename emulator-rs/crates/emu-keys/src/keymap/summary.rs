//! A text summary of a decoded image: counts and ids only, no strings from the image.

use super::anchors::Anchors;
use super::graph::{SLOTS, check, stats};
use super::sim::{ActionModel, DirVks};
use super::vk::{action_histogram, histogram, logical_to_vk, unexplained};
use super::walk::{DELL_MENU_WALK, consistent_pages, replay};
use super::windows::WINDOW_BYTES;
use super::{Found, image::AppImage};
use std::collections::BTreeMap;
use std::fmt::Write;

fn structure(s: &mut String, found: &Found) {
    let t = &found.table;
    let _ = writeln!(s, "page table: base {:#x} stride {:#x} rows {}", t.base, t.stride, t.rows.len());
    for p in &found.model.pages {
        let g = stats(p);
        let edges: Vec<String> =
            SLOTS.iter().zip(g.edges.iter().zip(&g.clamps)).map(|(n, (e, c))| format!("{n} {e}/{c}")).collect();
        let _ = writeln!(
            s,
            "page {}: windows {} nodes {} edges/clamps [{}] back-linked {} reached {}",
            p.id,
            g.windows,
            g.nodes,
            edges.join(", "),
            g.back_linked,
            g.reached
        );
    }
    let actions = action_histogram(&found.model);
    let _ = writeln!(s, "key arrays {}; vk histogram {:?}", found.model.key_arrays.len(), histogram(&found.model));
    let _ = writeln!(
        s,
        "action ids {} distinct, min {:?} max {:?}",
        actions.len(),
        actions.keys().next(),
        actions.keys().next_back()
    );
    let _ = writeln!(s, "checks: {:?}", check(&found.model));
}

fn code(s: &mut String, img: &AppImage<'_>, found: &Found, anchors: &Anchors) {
    for jt in anchors.jump_tables.iter().filter(|j| j.count <= 32) {
        let m = logical_to_vk(img, jt);
        if m.iter().flatten().count() * 2 >= m.len() && unexplained(&found.model, &m).is_empty() {
            let _ = writeln!(s, "logical-to-vk switch at {:#x}: {} entries, {:?}", jt.base, jt.count, m);
        }
    }
    let t = &found.table;
    let same = anchors.indexed.iter().filter(|a| a.stride == t.stride && a.base == Some(t.base)).count();
    let _ = writeln!(s, "code accesses indexing base {:#x} at stride {:#x}: {same}", t.base, t.stride);
    let _ = writeln!(s, "page-variable load sites in code: {}", anchors.abs_loads.len());
    let mut groups: BTreeMap<(u32, u32), usize> = BTreeMap::new();
    let mut variable: BTreeMap<(u32, i64), usize> = BTreeMap::new();
    for a in &anchors.indexed {
        match a.base {
            Some(b) if img.contains(b) && (a.stride >= 8 || (0x3e_0000..0x40_0000).contains(&b)) => {
                *groups.entry((b, a.stride)).or_insert(0) += 1;
            }
            None if a.stride == WINDOW_BYTES => *variable.entry((a.stride, a.field)).or_insert(0) += 1,
            _ => {}
        }
    }
    let _ =
        writeln!(s, "constant-base indexed accesses, table-data region or stride >= 8, (base, stride): {groups:x?}");
    let _ = writeln!(s, "variable-base accesses at the window-record stride (stride, field): {variable:x?}");
}

fn walk(s: &mut String, found: &Found) {
    let (am, dirs) = (ActionModel::dell_prior(), DirVks::dell());
    let pages = consistent_pages(&found.model, &am, &dirs, &DELL_MENU_WALK);
    let _ = writeln!(s, "stored walk consistent pages {pages:?}");
    if let Some(p) = pages.first() {
        let r = replay(&found.model, &am, &dirs, *p, &DELL_MENU_WALK);
        let _ = writeln!(s, "replay on page {p}: match/mismatch/assisted {:?}", r.counts());
    }
}

/// The summary lines. `anchors` may be empty (no code sweep); the code lines then show zero counts.
#[must_use]
pub fn render(img: &AppImage<'_>, found: &Found, anchors: &Anchors) -> String {
    let mut s = String::new();
    structure(&mut s, found);
    code(&mut s, img, found, anchors);
    walk(&mut s, found);
    s
}
