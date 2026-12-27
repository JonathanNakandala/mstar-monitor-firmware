//! What the tests of the installed menu with a stored calibration share.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing, clippy::print_stderr)]

use crate::custom_menu_live_cube_support::*;
use crate::custom_menu_live_stored_support::*;
use crate::custom_menu_live_support::*;
use crate::custom_menu_message_support::*;
use crate::custom_menu_source::*;
use crate::custom_menu_support::*;
use emu_machine::ScratchFlash;

pub(crate) const COPY: usize = 0x1_0000;
/// The HDR modes that have an entry of their own in the block.
pub(crate) const MODES_STORED: [u8; 3] = [2, 3, 4];

pub(crate) struct Installed {
    pub(crate) base: Vec<u8>,
    /// Copy A of the built image, as it will be written.
    pub(crate) copy: Vec<u8>,
}

impl Installed {
    /// None without the two images. Checks that they are the pair they are said to be.
    pub(crate) fn load() -> Option<Self> {
        Self::load_from("CAL_IMAGE")
    }

    /// The same with the built image named by another variable.
    pub(crate) fn load_from(variable: &str) -> Option<Self> {
        let read = |name: &str| std::env::var(name).ok().map(|p| emu_core::dump::read(p).unwrap().clone());
        let (Some(base), Some(image)) = (read("CAL_BASE"), read(variable)) else {
            eprintln!("skipped: no CAL_BASE and {variable}");
            return None;
        };
        use_build("menu_live");
        let body = built("menu_live.bin");
        let at = COPY_B as usize + 32;
        assert!(base[at..at + body.len()] == body[..], "the image runs another menu than the symbols are of");
        let a = COPIES[0] as usize;
        assert!(base[..a] == image[..a] && base[a + COPY..] == image[a + COPY..], "only copy A may differ");
        Some(Self { base, copy: image[a..a + COPY].to_vec() })
    }

    pub(crate) fn packed(&self) -> [Vec<u8>; 2] {
        TABLE_AT.map(|at| self.copy[at as usize..at as usize + 22_248].to_vec())
    }

    /// The block, for the emulator's own unit (its EEPROM is erased).
    pub(crate) fn block(&self) -> Vec<u8> {
        let mut block = self.copy[..LENGTH].to_vec();
        block[52..56].copy_from_slice(&unit().to_le_bytes());
        seal(block)
    }

    /// The monitor as installed, with these bytes in the calibration copies.
    pub(crate) fn with(&self, copies: &[(usize, &[u8])]) -> Monitor {
        let mut out = monitor(ScratchFlash::new(&self.base).unwrap());
        for (which, copy) in copies {
            out.image.put(COPIES[*which], copy).unwrap();
        }
        out
    }

    /// The whole copy with `block` in place of its own.
    pub(crate) fn copy_with(&self, block: &[u8]) -> Vec<u8> {
        let mut copy = self.copy.clone();
        copy[..LENGTH].copy_from_slice(block);
        copy
    }
}

/// Whether `block`, from `source`, is the data the menu last gave stock's load: `live_applied` is the CRC of that data, and
/// one of the menu's two RAM copies must hold every byte of it. (Which of the two is in force is a flag the compiler
/// packed, so it is not read.)
pub(crate) fn in_force(k: &Keys, source: u8, block: &[u8]) -> bool {
    let copies = k.run.m.read_memory(symbol("block"), 2 * LENGTH).unwrap();
    k.word_at(symbol("source")) == u32::from(source)
        && k.word_at(symbol("live_applied")) == crc_of(block)
        && copies.chunks(LENGTH).any(|held| held == block)
}

/// `mode` is on the screen with `block` and its table, matrix, curve and switches. Asks the monitor nothing.
pub(crate) fn shows(k: &Keys, mode: u8, source: u8, block: &[u8], tables: &[Table; 3], what: &str) {
    assert_eq!(k.word_at(symbol("source")), u32::from(source), "{what}, mode {mode}: source");
    assert!(in_force(k, source, block), "{what}, mode {mode}: the block in force");
    let switches = u32::from(block[32 + 2 * usize::from(mode - 2)]);
    assert_eq!(k.word_at(symbol("live_stages")), switches, "{what}, mode {mode}: switches");
    holds(k, &tables[usize::from(mode - 2)], &format!("{what}, mode {mode}"));
    assert_eq!(state(k), DISARMED, "{what}: nothing was unlocked");
}

/// The three modes' 3D tables as the monitor makes them of the packed ones; Pleasing keeps stock's.
pub(crate) fn tables_of(image: &Installed, stock: &Table) -> [Table; 3] {
    let [a, b] = image.packed();
    [unpacked(&a, stock), unpacked(&b, stock), stock.clone()]
}

/// Menu, messages and main loop work.
pub(crate) fn healthy(k: &mut Keys, what: &str) {
    assert_eq!((k.run.manager_phase(), k.run.which()), (ACTIVE, 'B'), "{what}");
    assert!(k.run.answers_ddc() && k.run.passes(30), "{what}");
}

/// One state of the two copies, and what it must lead to.
pub(crate) struct Case {
    pub(crate) name: &'static str,
    pub(crate) copies: Vec<(usize, Vec<u8>)>,
    /// The copy in force (0: none) and its block.
    pub(crate) source: u8,
    pub(crate) wanted: Vec<u8>,
    pub(crate) tables_used: bool,
    /// Page 4: the state, and the reason for each copy.
    pub(crate) page_state: u8,
    pub(crate) why: [u8; 2],
}

#[allow(clippy::too_many_lines)] // one list
pub(crate) fn cases(image: &Installed) -> Vec<Case> {
    let block = image.block();
    let whole = image.copy_with(&block);
    let newer = numbered(block.clone(), 9);
    let changed = |at: usize| {
        let mut copy = whole.clone();
        copy[at] ^= 1;
        copy
    };
    // A write that stopped: the first `n` sectors after the block's are there, the next one is erased, the block is not
    // there yet. fwtool writes in this order.
    let stopped = |n: usize| {
        let mut copy = vec![0_u8; COPY];
        copy[..0x1000].fill(0xFF);
        copy[0x4000..0x4000 + n * 0x1000].copy_from_slice(&whole[0x4000..0x4000 + n * 0x1000]);
        copy[0x4000 + n * 0x1000..0x5000 + n * 0x1000].fill(0xFF);
        copy
    };
    let mut in_block = whole.clone();
    in_block[0x800..0x1000].fill(0xFF);
    let mut wrong_unit = block.clone();
    wrong_unit[52] ^= 1;
    let wrong_unit = seal(wrong_unit);
    let second = image.copy_with(&newer);
    let mut second_damaged = second.clone();
    second_damaged[0x5000] ^= 1;
    let none: &[u8] = &[];
    let (a, b) = (COPY_A_USED, COPY_B_USED);
    let rows = [
        ("block damaged", vec![(0, changed(0x100))], 0, none, false, T_NONE, [W_NO_BLOCK, W_NO_BLOCK]),
        ("Reference table damaged", vec![(0, changed(0x5000))], a, &block, false, T_REFUSED, [W_DAMAGED, W_NO_BLOCK]),
        (
            "zoned table damaged",
            vec![(0, changed(0xB000))],
            a,
            &block,
            false,
            T_REFUSED,
            [W_DAMAGED + ZONED, W_NO_BLOCK],
        ),
        ("stopped in the first table sector", vec![(0, stopped(0))], 0, none, false, T_NONE, [W_NO_BLOCK, W_NO_BLOCK]),
        ("stopped half way", vec![(0, stopped(5))], 0, none, false, T_NONE, [W_NO_BLOCK, W_NO_BLOCK]),
        ("stopped in the last table sector", vec![(0, stopped(10))], 0, none, false, T_NONE, [W_NO_BLOCK, W_NO_BLOCK]),
        ("stopped in the block", vec![(0, in_block)], 0, none, false, T_NONE, [W_NO_BLOCK, W_NO_BLOCK]),
        (
            "another monitor",
            vec![(0, image.copy_with(&wrong_unit))],
            a,
            &wrong_unit,
            false,
            T_REFUSED,
            [W_UNIT, W_NO_BLOCK],
        ),
        ("both, B newer", vec![(0, whole.clone()), (1, second.clone())], b, &newer, true, T_HELD, [1, W_OK]),
        ("both, A newer", vec![(0, second.clone()), (1, whole.clone())], a, &newer, true, T_HELD, [W_OK, 1]),
        (
            "both, the newer B damaged",
            vec![(0, whole.clone()), (1, second_damaged)],
            a,
            &block,
            true,
            T_HELD,
            [W_OK, W_DAMAGED],
        ),
        ("both, B stopped", vec![(0, whole.clone()), (1, stopped(5))], a, &block, true, T_HELD, [W_OK, W_NO_BLOCK]),
        ("copy A erased", vec![(0, vec![0xFF; COPY])], 0, none, false, T_NONE, [W_NO_BLOCK, W_NO_BLOCK]),
    ];
    rows.into_iter()
        .map(|(name, copies, source, wanted, tables_used, page_state, why)| Case {
            name,
            copies,
            source,
            wanted: wanted.to_vec(),
            tables_used,
            page_state,
            why,
        })
        .collect()
}
