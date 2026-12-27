//! Window records, navigation arrays and key-event arrays, and the model that ties them to a page table.

use super::image::AppImage;
use super::pages::PageTable;
use super::variant::Params;
use std::collections::BTreeMap;

/// Size of one window record [C, Dell]: u8 class at 0, data pointer at 4, u8 initial state at 8, navigation pointer
/// at 12, key-event pointer at 16 (little endian, natural alignment).
pub const WINDOW_BYTES: u32 = 20;
/// The window class bound the default dispatcher uses (classes above it fall to the default procedure) [prior C].
pub const MAX_CLASS: u8 = 0x18;
/// The "no window" id (also an unreachable navigation target).
pub const NO_WINDOW: u16 = 0xFFFF;
/// A key array longer than this is not read (a guard, not a format limit).
pub const MAX_KEY_ENTRIES: usize = 64;

/// One window record.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Window {
    /// Window class (index of the window procedure).
    pub class: u8,
    /// Private data pointer (0 = none).
    pub data_ptr: u32,
    /// Initial state flags.
    pub init_state: u8,
    /// Address of the four-u16 navigation array (0 = none).
    pub nav_ptr: u32,
    /// Address of the key-event array (0 = none).
    pub key_ptr: u32,
}

/// One key event: a virtual key (7 bits) and an action id (12 bits).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct KeyEvent {
    /// Virtual key, the low 7 bits of the word (the default procedure masks with 0x7f) [C, code read].
    pub vk: u8,
    /// Action id, bits 16..28 of the word.
    pub action: u16,
}

/// Reads the window at `addr` with the Dell layout; `None` when a pointer field is neither null nor inside the image
/// or the class is above [`MAX_CLASS`].
#[must_use]
pub fn parse_window(img: &AppImage<'_>, addr: u32) -> Option<Window> {
    super::variant::parse_window_with(img, addr, &Params::DELL)
}

/// Four window ids in the order up, down, left, right.
#[must_use]
pub fn read_nav(img: &AppImage<'_>, ptr: u32) -> Option<[u16; 4]> {
    let g = |i: u32| img.u16(ptr + 2 * i);
    Some([g(0)?, g(1)?, g(2)?, g(3)?])
}

/// Reads a key array with the Dell layout: words until one whose low 7 bits are zero (the terminator is not
/// returned). `None` when the array leaves the image or passes [`MAX_KEY_ENTRIES`] without a terminator. The second
/// value counts words with bits set outside the vk and action fields (bits 7..16 and 28..32).
#[must_use]
pub fn read_key_array(img: &AppImage<'_>, ptr: u32) -> Option<(Vec<KeyEvent>, usize)> {
    super::variant::read_key_array_with(img, ptr, &Params::DELL)
}

/// One decoded page: its windows and, per window, the navigation array.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PageModel {
    /// Page id (the row index).
    pub id: usize,
    /// Windows in id order; `windows[i]` is window id `i`.
    pub windows: Vec<Window>,
    /// Navigation array per window, if the window has one.
    pub nav: Vec<Option<[u16; 4]>>,
    /// Default focus from the row.
    pub default_focus: u16,
    /// Address of the window list.
    pub list: u32,
}

/// All decoded pages and the distinct key arrays they reference.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct KeyMapModel {
    /// Pages 1.. (index `id - 1`).
    pub pages: Vec<PageModel>,
    /// Key arrays by address.
    pub key_arrays: BTreeMap<u32, Vec<KeyEvent>>,
    /// Windows whose record failed validation (their pages are cut at the first such window).
    pub bad_windows: usize,
    /// Key words with stray bits (see [`read_key_array`]).
    pub stray_key_bits: usize,
    /// Window record size the model was decoded with (0 = the Dell [`WINDOW_BYTES`]).
    pub win_stride: u32,
}

/// Decodes every page of `table` with the Dell layout. A page whose first window does not parse yields no windows.
#[must_use]
pub fn decode(img: &AppImage<'_>, table: &PageTable) -> KeyMapModel {
    super::variant::decode_with(img, table, &Params::DELL)
}

impl KeyMapModel {
    /// The window record size of this model.
    #[must_use]
    pub const fn stride(&self) -> u32 {
        if self.win_stride == 0 { WINDOW_BYTES } else { self.win_stride }
    }

    /// The page with id `id` (1..).
    #[must_use]
    pub fn page(&self, id: usize) -> Option<&PageModel> {
        id.checked_sub(1).and_then(|i| self.pages.get(i))
    }

    /// The key events of window `win` on page `id`.
    #[must_use]
    pub fn keys_of(&self, id: usize, win: u16) -> Option<&[KeyEvent]> {
        let w = self.page(id)?.windows.get(usize::from(win))?;
        self.key_arrays.get(&w.key_ptr).map(Vec::as_slice)
    }
}
