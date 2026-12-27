//! Offline key-map decoder: from an application image alone, find the page table, the window lists, the
//! navigation arrays and the key-event arrays, build the focus graph and replay a stored key walk without the CPU.
//!
//! The structures follow the window model of the chip vendor's menu library (page row, window record, four-id navigation
//! array, key-event array);
//! every field here is a hypothesis tested against the Dell image, and [`find`] answers [`NoWindowList`] when the data do
//! not fit (a flat state machine such as the KTC or GP27U would). Nothing in this module executes code or reads a
//! partition; it reads the application image the caller hands it. Vendor strings are never read or printed.
//!
//! Layout [C, Dell, little endian]: see [`pages::PageRow`], [`windows::Window`] and [`windows::KeyEvent`].

pub mod anchors;
pub mod family;
pub mod flat;
pub mod flat_edges;
pub mod flat_graph;
pub mod flat_json;
pub mod flat_ops;
pub mod flat_paths;
pub mod flat_types;
pub mod flat_walk;
pub mod graph;
pub mod image;
pub mod pages;
pub mod real;
pub mod real_grade;
pub mod sim;
pub mod stored;
pub mod summary;
pub mod variant;
pub mod vk;
pub mod walk;
pub mod windows;

use image::AppImage;
use pages::PageTable;
use variant::Params;
use windows::KeyMapModel;

/// The strides the data scan tries (the Dell row is 0x30; the neighbours are other plausible natural-alignment sizes).
pub const SCAN_STRIDES: [u32; 8] = [0x30, 0x2c, 0x34, 0x28, 0x38, 0x3c, 0x40, 0x24];

/// The image holds no window list: no page-table candidate decodes to windows with navigation or key arrays.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct NoWindowList {
    /// Page-table candidates that were tried and rejected.
    pub candidates: usize,
}

/// A decoded page table and the model built from it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Found {
    /// The page table.
    pub table: PageTable,
    /// The windows, navigation and key arrays.
    pub model: KeyMapModel,
    /// The layout parameters the model was decoded with.
    pub params: Params,
}

/// Finds the page table by data scan and decodes it with the Dell layout ([`find_with`] with [`Params::DELL`]).
///
/// # Errors
/// [`NoWindowList`] when no candidate qualifies; the caller reports it and does not guess.
pub fn find(img: &AppImage<'_>) -> Result<Found, NoWindowList> {
    find_with(img, &Params::DELL)
}

/// Finds the page table by data scan and decodes it with `p`. A candidate is accepted when its model has at least one page
/// whose windows all parse and at least one navigation array and one key array; the one with the most windows wins.
///
/// # Errors
/// [`NoWindowList`] when no candidate qualifies; the caller reports it and does not guess.
pub fn find_with(img: &AppImage<'_>, p: &Params) -> Result<Found, NoWindowList> {
    let view = p.view(img);
    let cands = pages::scan(&view, &SCAN_STRIDES, 2);
    let n = cands.len();
    cands
        .into_iter()
        .map(|table| {
            let model = variant::decode_with(&view, &table, p);
            Found { table, model, params: *p }
        })
        .filter(|f| {
            f.model.bad_windows == 0
                && !f.model.key_arrays.is_empty()
                && f.model.pages.iter().any(|p| p.nav.iter().any(Option::is_some))
        })
        .max_by_key(|f| f.model.pages.iter().map(|p| p.windows.len()).sum::<usize>())
        .ok_or(NoWindowList { candidates: n })
}

/// Tries every variant of [`Params::variants`] and returns the ones that decode, best first (fewest structural
/// violations, then most windows). An empty result is "no window list in any variant".
#[must_use]
pub fn detect(img: &AppImage<'_>) -> Vec<Found> {
    let mut v: Vec<Found> = Params::variants().iter().filter_map(|p| find_with(img, p).ok()).collect();
    v.sort_by_key(|f| {
        let c = graph::check(&f.model);
        let bad = c.nav_out_of_range
            + c.nav_unreadable
            + c.key_unterminated
            + c.key_overlaps
            + c.list_overlaps
            + c.stray_key_bits;
        (bad, std::cmp::Reverse(f.model.pages.iter().map(|p| p.windows.len()).sum::<usize>()))
    });
    v
}

impl std::fmt::Display for NoWindowList {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "no window list found ({} page-table candidates tried)", self.candidates)
    }
}

impl std::error::Error for NoWindowList {}
