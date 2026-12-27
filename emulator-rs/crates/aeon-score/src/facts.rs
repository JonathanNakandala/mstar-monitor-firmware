//! Facts read off the instruction list of one function: tiers, bans, unconfirmed forms and shape provenance (HW-B).

use std::collections::BTreeMap;

use aeon_confidence::Tier;

use crate::ctx::Ctx;
use crate::item::Item;

/// An operand shape stock code never uses with this mnemonic.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Unseen {
    /// Mnemonic.
    pub mnemonic: String,
    /// Shape code.
    pub shape: String,
    /// Why it counts as unseen.
    pub reason: String,
}

/// One admitted unconfirmed form (tier worse than T0).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Admitted {
    /// Mnemonic.
    pub mnemonic: String,
    /// Its tier on the board.
    pub tier: Tier,
    /// Occurrences.
    pub count: usize,
}

/// Instruction facts of one function.
#[derive(Clone, Debug)]
pub struct Insns {
    /// Instruction count.
    pub count: usize,
    /// Histogram `[T0, T1, T2, T3, T4]`.
    pub hist: [usize; 5],
    /// Worst tier present (T0 for an empty list; emptiness is caught by the inputs check).
    pub max_tier: Tier,
    /// Banned mnemonics used, sorted.
    pub banned: Vec<String>,
    /// Unseen shapes, sorted.
    pub unseen: Vec<Unseen>,
    /// Forms with tier worse than T0, sorted by mnemonic.
    pub admitted: Vec<Admitted>,
    /// Some mnemonic has no tier row for this board (the tier is borrowed or capped).
    pub board_unverified: bool,
}

fn unseen_reason(ctx: &Ctx, name: &str, shape: &str) -> Option<String> {
    let seen = ctx.conf.shapes_of(name);
    if seen.iter().any(|s| s == shape) {
        return None;
    }
    Some(if seen.is_empty() {
        "stock code never uses this mnemonic (no shape recorded)".to_owned()
    } else {
        format!("stock code uses this mnemonic only with {} other shape(s)", seen.len())
    })
}

/// Collect the facts of `items` on `ctx`'s board.
#[must_use]
pub fn collect(items: &[Item], ctx: &Ctx) -> Insns {
    let mut hist = [0usize; 5];
    let mut counts: BTreeMap<&str, (Tier, usize)> = BTreeMap::new();
    let mut shapes = std::collections::BTreeSet::new();
    for item in items {
        let tier = ctx.tier(&item.mnemonic);
        if let Some(slot) = hist.get_mut(tier as usize) {
            *slot += 1;
        }
        counts.entry(item.mnemonic.as_str()).or_insert((tier, 0)).1 += 1;
        let name = ctx.conf.alias_target(&item.mnemonic).unwrap_or(&item.mnemonic);
        if let Some(reason) = unseen_reason(ctx, name, &item.shape()) {
            shapes.insert(Unseen { mnemonic: item.mnemonic.clone(), shape: item.shape(), reason });
        }
    }
    let name_of = |m: &str| ctx.conf.alias_target(m).unwrap_or(m).to_owned();
    let banned = counts.keys().filter(|m| ctx.conf.ban_of(&name_of(m)).is_some()).map(|m| (*m).to_owned()).collect();
    let admitted = counts
        .iter()
        .filter(|(_, (t, _))| *t != Tier::T0)
        .map(|(m, (t, n))| Admitted { mnemonic: (*m).to_owned(), tier: *t, count: *n })
        .collect();
    Insns {
        count: items.len(),
        max_tier: counts.values().map(|(t, _)| *t).max().unwrap_or(Tier::T0),
        hist,
        banned,
        unseen: shapes.into_iter().collect(),
        admitted,
        board_unverified: ctx.tiers_unverified()
            || counts
                .keys()
                .any(|m| ctx.conf.form(&name_of(m)).is_none_or(|f| !f.boards.contains_key(&ctx.source.tier_board))),
    }
}
