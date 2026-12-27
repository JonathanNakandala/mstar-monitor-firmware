//! The page table: rows of a fixed stride, found from the data alone (row 0 without fields, the rows after it plausible).

use super::image::AppImage;

/// The Dell row stride, read from the page-table getter code (`anchors`); the data scan also tries the neighbours.
pub const DELL_ROW_STRIDE: u32 = 0x30;

/// One page row. Offsets: count 0, window list 4, alpha list 8, page key map 0xc, gwin 0x10, x y w h 0x14..0x24,
/// enable-alpha byte 0x24, alpha byte 0x25, default focus (u16) 0x2e. Words are little endian [C, Dell data].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PageRow {
    /// Number of window records.
    pub n_windows: u32,
    /// Address of the window list.
    pub window_list: u32,
    /// Address of the per-window alpha list.
    pub alpha_list: u32,
    /// Address of a page-level key map (0 = none).
    pub key_map: u32,
    /// GOP window id.
    pub gwin: u32,
    /// Page rectangle x, y, w, h.
    pub rect: [u32; 4],
    /// Page alpha byte.
    pub alpha: u8,
    /// Default focus window (u16 at 0x2e).
    pub default_focus: u16,
}

/// A run of rows at a base address; row 0 is the all-zero dummy row.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PageTable {
    /// Run-time address of row 0.
    pub base: u32,
    /// Row size in bytes.
    pub stride: u32,
    /// Rows 1..: `rows[i]` is page id `i + 1`.
    pub rows: Vec<PageRow>,
}

/// Reads the row at `addr` if every field is plausible: count 1..=0x4000, window list inside the image, alpha list
/// null or inside, key map null or inside, gwin below 8, a non-empty rectangle of at most 16384 on a side.
#[must_use]
pub fn parse_row(img: &AppImage<'_>, addr: u32) -> Option<PageRow> {
    let w = |o: u32| img.u32(addr.checked_add(o)?);
    let n_windows = w(0)?;
    let (window_list, alpha_list, key_map, gwin) = (w(4)?, w(8)?, w(0xc)?, w(0x10)?);
    let rect = [w(0x14)?, w(0x18)?, w(0x1c)?, w(0x20)?];
    let ok = (1..=0x4000).contains(&n_windows)
        && img.is_ptr(window_list)
        && (alpha_list == 0 || img.is_ptr(alpha_list))
        && (key_map == 0 || img.is_ptr(key_map))
        && gwin < 8
        && rect[0] < 16384
        && rect[1] < 16384
        && (1..=16384).contains(&rect[2])
        && (1..=16384).contains(&rect[3]);
    ok.then(|| PageRow {
        n_windows,
        window_list,
        alpha_list,
        key_map,
        gwin,
        rect,
        alpha: img.u8(addr.wrapping_add(0x25)).unwrap_or(0),
        default_focus: img.u16(addr.wrapping_add(0x2e)).unwrap_or(0),
    })
}

/// The dummy row: the count, pointer, gwin and rectangle fields (the first 0x24 bytes) are all zero. The Dell dummy row
/// still has a flag byte set after them, so the tail is not required to be zero.
fn row_is_zero(img: &AppImage<'_>, addr: u32, stride: u32) -> bool {
    img.slice(addr, stride.min(0x24) as usize).is_some_and(|s| s.iter().all(|b| *b == 0))
}

/// Looks for tables at `stride`: an all-zero row followed by at least `min_rows` plausible rows. Candidates that sit
/// inside a longer one are dropped. An empty result means "no page table found".
#[must_use]
pub fn scan_stride(img: &AppImage<'_>, stride: u32, min_rows: usize) -> Vec<PageTable> {
    let mut out: Vec<PageTable> = Vec::new();
    let mut addr = img.base().next_multiple_of(4);
    while addr.saturating_add(stride) <= img.end() {
        if out.last().is_none_or(|t| addr >= t.base + stride * (t.rows.len() as u32 + 1))
            && row_is_zero(img, addr, stride)
        {
            let rows: Vec<PageRow> = (1u32..).map_while(|i| parse_row(img, addr + stride * i)).take(64).collect();
            if rows.len() >= min_rows {
                out.push(PageTable { base: addr, stride, rows });
            }
        }
        addr += 4;
    }
    out
}

/// Scans every stride in `strides` and returns the candidates, longest first.
#[must_use]
pub fn scan(img: &AppImage<'_>, strides: &[u32], min_rows: usize) -> Vec<PageTable> {
    let mut all: Vec<PageTable> = strides.iter().flat_map(|s| scan_stride(img, *s, min_rows)).collect();
    all.sort_by_key(|t| std::cmp::Reverse(t.rows.len()));
    all
}
