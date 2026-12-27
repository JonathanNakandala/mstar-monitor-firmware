//! The `sequence` write mode of the `events` group: a register that returns a list of values, one per read, the way a
//! hardware FIFO or a frame register does (an IR-style code the firmware reads byte by byte). A `level` write returns one
//! constant for every read, which cannot give two different bytes from one address.
//!
//! Keys of `{"kind": "write", "mode": "sequence", ...}`: `address`, `width` (1, 2 or 4 bytes per element), `order`
//! (little or big, the byte layout of one element in memory order), `values` (a non-empty list, at most 256) and
//! `after`: what the next read returns once the last value was read: `hold` (the last value again, default), `cycle`
//! (the first value again: a frame the firmware reads whole on every call) or `release` (the sequence ends; the byte
//! reads as before, the table or the latch). An element is consumed by the read that covers its last byte. A `release` effect
//! on the address ends a sequence early.

use super::events::{Effect, Order};
use super::json::{Obj, Res, array, num, only, opt_num, opt_text, req_num};

/// The longest list.
const MAX_VALUES: usize = 256;

/// What the reads return once the list is used up.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum After {
    /// The last value, until released.
    Hold,
    /// Start again from the first value.
    Cycle,
    /// The sequence ends.
    Release,
}

/// Parses a `write` effect whose `mode` is `sequence` (`kind`, `mode` and `reads` are known to be there).
pub(super) fn sequence(o: &Obj, path: &str) -> Res<Effect> {
    only(o, path, &["kind", "address", "values", "width", "order", "after", "mode", "reads"])?;
    let width = match req_num(o, "width", path)? {
        w @ (1 | 2 | 4) => w as u8,
        _ => return Err(format!("{path}.width: 1, 2 or 4 bytes")),
    };
    let order = match opt_text(o, "order", path)?.as_deref() {
        None | Some("little") => Order::Little,
        Some("big") => Order::Big,
        Some(_) => return Err(format!("{path}.order: \"little\" or \"big\"")),
    };
    let after = match opt_text(o, "after", path)?.as_deref() {
        None | Some("hold") => After::Hold,
        Some("cycle") => After::Cycle,
        Some("release") => After::Release,
        Some(_) => return Err(format!("{path}.after: \"hold\", \"cycle\" or \"release\"")),
    };
    let list = array(o, "values", path)?;
    if list.is_empty() || list.len() > MAX_VALUES {
        return Err(format!("{path}.values: 1 to {MAX_VALUES} values"));
    }
    let mut values = Vec::new();
    for (i, v) in list.iter().enumerate() {
        let p = format!("{path}.values[{i}]");
        let n = num(v, &p)?;
        if width < 4 && n >> (8 * u32::from(width)) != 0 {
            return Err(format!("{p}: does not fit {width} byte(s)"));
        }
        values.push(n);
    }
    let lane = opt_num(o, "lane", path)?.unwrap_or(0);
    let address = req_num(o, "address", path)?.checked_add(lane).ok_or_else(|| format!("{path}.address"))?;
    Ok(Effect::Sequence { address, values, width, order, after })
}
