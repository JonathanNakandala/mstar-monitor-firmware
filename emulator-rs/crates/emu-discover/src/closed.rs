//! Registers that stay closed: the project's refusal list (`data/boards/refused_spans.json`, checked by
//! `emu_machine::events::check_row`). A run may touch them, as every learn-mode run may, but discovery proposes no answer for
//! them, does not show the code around the access, never puts them into an overlay, and a run that stops on one ends there.

use crate::model::{Class, Model, Proposal, UnknownRead};
use emu_machine::events::check_row;

/// Register space, the only place the list speaks about.
const MMIO: std::ops::Range<u32> = 0xA000_0000..0xA100_0000;
/// The evidence text of a proposal for a closed register.
pub(crate) const WHY: &str = "on the project's list of closed registers: no answer is proposed, on purpose";

/// True if `address` is on the refusal list for this board (a list that cannot be read closes every register).
#[must_use]
pub fn is_closed(board: &str, address: u32) -> bool {
    MMIO.contains(&address) && check_row(board, address).is_err()
}

/// Takes everything derived from the code out of a closed read.
pub(crate) fn blank(r: &mut UnknownRead) {
    r.context = Vec::new();
    r.usage = Default::default();
    r.class = Class::Unknown;
}

/// Turns a proposal for a closed register into one that says only that.
pub(crate) fn seal(p: &mut Proposal) {
    (p.closed, p.model, p.grade, p.needs_review) = (true, Model::Latch, 'U', true);
    (p.class, p.evidence, p.source) = (Class::Unknown, WHY.to_owned(), "none".to_owned());
    p.borrowed.clear();
}
