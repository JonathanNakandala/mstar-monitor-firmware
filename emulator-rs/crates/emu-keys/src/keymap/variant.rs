//! Layout parameters: the Dell layout as one value, the variants the auto-detection tries, and the decoders that
//! take a [`Params`]. The Dell functions in [`super::windows`] call these with [`Params::DELL`].

use super::image::AppImage;
use super::pages::PageTable;
use super::windows::{KeyEvent, KeyMapModel, MAX_KEY_ENTRIES, PageModel, Window};

/// Byte offsets of the window-record fields and the record size.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct WinLayout {
    /// Record size.
    pub stride: u32,
    /// Window class (u8).
    pub class: u32,
    /// Private data pointer (u32).
    pub data: u32,
    /// Initial state (u8).
    pub state: u32,
    /// Navigation array pointer (u32).
    pub nav: u32,
    /// Key-event array pointer (u32).
    pub key: u32,
}

/// Everything about the byte layout that differs between families or is still a hypothesis.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Params {
    /// Halfwords and words are big endian.
    pub big_endian: bool,
    /// Width of the virtual-key field of a key word (7 on the Dell, 6 in the chip vendor's menu library).
    pub vk_bits: u8,
    /// Bit position of the 12-bit action field.
    pub action_shift: u32,
    /// Window class bound (classes above it make the record invalid).
    pub max_class: u8,
    /// Window record layout.
    pub win: WinLayout,
}

/// The Dell window record: stride 20, class 0, data 4, state 8, navigation 12, key array 16.
pub const DELL_WIN: WinLayout = WinLayout { stride: 20, class: 0, data: 4, state: 8, nav: 12, key: 16 };
/// A packed record (hypothesis for a 16-byte stride): class 0, state 1, data 4, navigation 8, key array 12.
pub const PACKED_WIN: WinLayout = WinLayout { stride: 16, class: 0, data: 4, state: 1, nav: 8, key: 12 };

impl Params {
    /// The Dell layout [C]: little endian, 7-bit virtual key, action at bit 16, class bound 0x18.
    pub const DELL: Self = Self { big_endian: false, vk_bits: 7, action_shift: 16, max_class: 0x18, win: DELL_WIN };

    /// The variants the auto-detection tries, the Dell reading first: both endiannesses, 7- and 6-bit virtual keys, the
    /// 20-byte and the packed 16-byte record. The class bound is relaxed to 0x3f (the Samsung G5 uses classes to 25).
    #[must_use]
    pub fn variants() -> Vec<Self> {
        let mut v = Vec::new();
        for win in [DELL_WIN, PACKED_WIN] {
            for big_endian in [false, true] {
                for vk_bits in [7, 6] {
                    v.push(Self { big_endian, vk_bits, action_shift: 16, max_class: 0x3f, win });
                }
            }
        }
        v
    }

    /// A short label such as `le vk7 rec20`.
    #[must_use]
    pub fn label(&self) -> String {
        let e = if self.big_endian { "be" } else { "le" };
        format!("{e} vk{} rec{}", self.vk_bits, self.win.stride)
    }

    /// The image read with this endianness.
    #[must_use]
    pub const fn view<'a>(&self, img: &AppImage<'a>) -> AppImage<'a> {
        img.with_big_endian(self.big_endian)
    }

    /// The mask of the virtual-key field.
    #[must_use]
    pub const fn vk_mask(&self) -> u32 {
        (1 << self.vk_bits) - 1
    }
}

/// Reads the window at `addr` (the image already has the right endianness); `None` when a pointer field is neither null
/// nor inside the image (the data pointer only needs to be word aligned) or the class is above the bound.
#[must_use]
pub fn parse_window_with(img: &AppImage<'_>, addr: u32, p: &Params) -> Option<Window> {
    let l = &p.win;
    let w = Window {
        class: img.u8(addr.checked_add(l.class)?)?,
        data_ptr: img.u32(addr.checked_add(l.data)?)?,
        init_state: img.u8(addr.checked_add(l.state)?)?,
        nav_ptr: img.u32(addr.checked_add(l.nav)?)?,
        key_ptr: img.u32(addr.checked_add(l.key)?)?,
    };
    let ptr_ok = |q: u32, align: u32| q == 0 || img.is_ptr_aligned(q, align);
    (w.class <= p.max_class && w.data_ptr.is_multiple_of(4) && ptr_ok(w.nav_ptr, 2) && ptr_ok(w.key_ptr, 4))
        .then_some(w)
}

/// Reads a key array: words until one whose low `vk_bits` bits are zero. Second value: words with stray bits.
#[must_use]
pub fn read_key_array_with(img: &AppImage<'_>, ptr: u32, p: &Params) -> Option<(Vec<KeyEvent>, usize)> {
    let known = p.vk_mask() | (0xfff << p.action_shift);
    let (mut out, mut stray) = (Vec::new(), 0);
    for i in 0..=MAX_KEY_ENTRIES as u32 {
        let word = img.u32(ptr + 4 * i)?;
        if word.trailing_zeros() >= u32::from(p.vk_bits) {
            return Some((out, stray));
        }
        stray += usize::from(word & !known != 0);
        out.push(KeyEvent { vk: (word & p.vk_mask()) as u8, action: ((word >> p.action_shift) & 0xfff) as u16 });
    }
    None
}

/// Decodes every page of `table` with `p`; `img` must already be read with the endianness of `p` (see [`Params::view`]).
#[must_use]
pub fn decode_with(img: &AppImage<'_>, table: &PageTable, p: &Params) -> KeyMapModel {
    let mut model = KeyMapModel { win_stride: p.win.stride, ..KeyMapModel::default() };
    for (i, row) in table.rows.iter().enumerate() {
        let mut page = PageModel {
            id: i + 1,
            windows: Vec::new(),
            nav: Vec::new(),
            default_focus: row.default_focus,
            list: row.window_list,
        };
        for n in 0..row.n_windows {
            let Some(w) = parse_window_with(img, row.window_list + n * p.win.stride, p) else {
                model.bad_windows += 1;
                break;
            };
            page.nav.push((w.nav_ptr != 0).then(|| super::windows::read_nav(img, w.nav_ptr)).flatten());
            if w.key_ptr != 0
                && !model.key_arrays.contains_key(&w.key_ptr)
                && let Some((events, stray)) = read_key_array_with(img, w.key_ptr, p)
            {
                model.stray_key_bits += stray;
                model.key_arrays.insert(w.key_ptr, events);
            }
            page.windows.push(w);
        }
        model.pages.push(page);
    }
    model
}
