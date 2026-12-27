//! Family probe: one report for an application image, whichever model it has. Counts, ids and addresses only.

use super::anchors::{self, Anchors};
use super::flat::{self, StrPageTable, StrTable};
use super::graph::{SLOTS, check, stats};
use super::image::AppImage;
use super::vk::{histogram, logical_to_vk, unexplained};
use super::{Found, detect};
use std::collections::BTreeSet;
use std::fmt::Write;

/// Run-time address where the application memory read starts.
pub const APP_BASE: u32 = 0x20_3800;
/// Bytes of application memory read (covers the data section of every family).
pub const APP_LEN: usize = 0x40_0000;

/// The flat-model facts of an image without a window list.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Flat {
    /// Language-record runs.
    pub tables: Vec<StrTable>,
    /// Word tables naming them.
    pub pages: Vec<StrPageTable>,
    /// Where the code loads the table index from: address, access sites, table base of the first site.
    pub state: Vec<(u32, usize, u32)>,
    /// Per probed address (the best state candidate first, then the caller's): constants stored, store sites, sites whose value is not a constant.
    pub stores: Vec<(u32, BTreeSet<i64>, usize, usize)>,
}

/// Probes the flat model. `extra` are further addresses (such as a key-index byte) whose constant stores are listed.
#[must_use]
pub fn flat_probe(img: &AppImage<'_>, extra: &[u32]) -> Flat {
    let tables = flat::string_tables(img);
    let pages = flat::page_tables(img, &tables);
    let state = flat::state_candidates(&anchors::sweep(img, &[]), &pages);
    let targets: Vec<u32> = state.iter().take(1).map(|s| s.0).chain(extra.iter().copied()).collect();
    let a: Anchors = if targets.is_empty() { Anchors::default() } else { anchors::sweep(img, &targets) };
    let stores = targets
        .iter()
        .map(|t| {
            let (v, n, u) = flat::stored_values(&a, *t);
            (*t, v, n, u)
        })
        .collect();
    Flat { tables, pages, state, stores }
}

#[allow(clippy::many_single_char_names)]
fn window_section(s: &mut String, img: &AppImage<'_>, f: &Found) {
    let t = &f.table;
    let _ = writeln!(
        s,
        "model: window list, {} (page table {:#x} stride {:#x}, {} pages)",
        f.params.label(),
        t.base,
        t.stride,
        t.rows.len()
    );
    let sizes: Vec<usize> = f.model.pages.iter().map(|p| p.windows.len()).collect();
    let _ = writeln!(s, "windows per page: {sizes:?}");
    let _ = writeln!(s, "checks: {:?}", check(&f.model));
    let _ = writeln!(s, "vk histogram {:?}; key arrays {}", histogram(&f.model), f.model.key_arrays.len());
    if let Some(p) = f.model.pages.iter().max_by_key(|p| stats(p).nodes) {
        let g = stats(p);
        let e: Vec<String> =
            SLOTS.iter().zip(g.edges.iter().zip(&g.clamps)).map(|(n, (e, c))| format!("{n} {e}/{c}")).collect();
        let _ = writeln!(
            s,
            "largest focus graph: page {} nodes {} edges/clamps [{}] back-linked {}",
            p.id,
            g.nodes,
            e.join(", "),
            g.back_linked
        );
    }
    let view = f.params.view(img);
    for jt in anchors::sweep(&view, &[]).jump_tables.iter().filter(|j| j.count <= 40) {
        let m = logical_to_vk(&view, jt);
        if m.iter().flatten().filter(|v| **v != 0).count() >= 4 && unexplained(&f.model, &m).is_empty() {
            let _ = writeln!(s, "logical-to-vk switch at {:#x}: {} entries {m:?}", jt.base, jt.count);
        }
    }
}

fn flat_section(s: &mut String, flat: &Flat) {
    let _ = writeln!(s, "model: no window list; flat probe: {} language-record runs", flat.tables.len());
    for p in &flat.pages {
        let _ = writeln!(
            s,
            "state-indexed string page table at {:#x}: {} entries, {} non-zero, {} distinct tables",
            p.first, p.entries, p.non_zero, p.distinct
        );
    }
    let _ = writeln!(s, "table index loaded from (address, sites): {:x?}", flat.state);
    for (a, v, n, u) in &flat.stores {
        let _ = writeln!(s, "stores to {a:#x}: {n} sites ({u} not constant), constant values {v:x?}");
    }
}

/// The report of one image: every window-list variant that decodes (best first) or the flat probe.
#[must_use]
pub fn report(img: &AppImage<'_>) -> String {
    report_with(img, &[])
}

/// As [`report`], listing the constant stores to the `extra` addresses in the flat case.
#[must_use]
pub fn report_with(img: &AppImage<'_>, extra: &[u32]) -> String {
    let mut s = String::new();
    let found = detect(img);
    for f in &found {
        let n: usize = f.model.pages.iter().map(|p| p.windows.len()).sum();
        let _ = writeln!(s, "variant {}: {n} windows, violations-free {}", f.params.label(), check(&f.model).clean());
    }
    match found.first() {
        Some(f) => window_section(&mut s, img, f),
        None => flat_section(&mut s, &flat_probe(img, extra)),
    }
    s
}
