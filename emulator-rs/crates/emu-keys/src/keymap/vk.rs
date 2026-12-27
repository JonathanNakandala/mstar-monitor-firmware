//! Virtual-key numbering recovered from data: the histogram of the first field of every key array, and the logical-key
//! to virtual-key switch (a jump table whose cases load a constant), cross-checked against each other.

use super::anchors::JumpTable;
use super::image::AppImage;
use super::windows::KeyMapModel;
use emu_aeon_decode::decode;
use emu_core::Addr;
use std::collections::{BTreeMap, BTreeSet};

/// How often each virtual key starts an entry, over the distinct key arrays.
#[must_use]
pub fn histogram(model: &KeyMapModel) -> BTreeMap<u8, usize> {
    let mut h = BTreeMap::new();
    for e in model.key_arrays.values().flatten() {
        *h.entry(e.vk).or_insert(0) += 1;
    }
    h
}

/// How often each action id occurs, over the distinct key arrays.
#[must_use]
pub fn action_histogram(model: &KeyMapModel) -> BTreeMap<u16, usize> {
    let mut h = BTreeMap::new();
    for e in model.key_arrays.values().flatten() {
        *h.entry(e.action).or_insert(0) += 1;
    }
    h
}

/// The constant a case loads into its result register: the first instruction at `addr` must be a move or an or-with-r0
/// into r3 (the return register). `None` for any other first instruction.
fn case_constant(img: &AppImage<'_>, addr: u32) -> Option<u32> {
    let bytes = img.slice(addr, 4.min(img.end().saturating_sub(addr) as usize))?;
    let (insn, _) = decode(Addr::new(addr), bytes).ok()?;
    let text = insn.to_string();
    let (head, rest) = text.split_once(' ')?;
    let ops: Vec<&str> = rest.split(',').map(str::trim).collect();
    let movi = head.ends_with("movi") && ops.first() == Some(&"r3");
    let ori = head.ends_with("ori") && ops.first() == Some(&"r3") && ops.get(1) == Some(&"r0");
    let v = ops.last()?.strip_prefix("0x")?;
    (movi || ori).then(|| u32::from_str_radix(v, 16).ok()).flatten()
}

/// The logical-key to virtual-key switch: for each table entry, the virtual key its case returns (`None` when the case
/// does not start with a constant load). Entry values are read as run-time addresses.
#[must_use]
pub fn logical_to_vk(img: &AppImage<'_>, jt: &JumpTable) -> Vec<Option<u32>> {
    (0..jt.count).map(|i| img.u32(jt.base + 4 * i).and_then(|t| case_constant(img, t))).collect()
}

/// Virtual keys the key arrays use that the logical switch can never return: empty when the two views agree.
#[must_use]
pub fn unexplained(model: &KeyMapModel, table: &[Option<u32>]) -> Vec<u8> {
    let out: BTreeSet<u32> = table.iter().flatten().copied().collect();
    histogram(model).keys().copied().filter(|v| !out.contains(&u32::from(*v))).collect()
}
