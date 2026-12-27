//! Cross-image reuse: the same address in the register tables (and `fixed_reads` / self-clear devices) of the known boards.

use crate::model::{Borrowed, Model, Proposal};
use emu_bus::{Kind, StrictTable};
use emu_machine::{embedded, embedded_ids};

/// What one known board says about registers.
pub struct Known {
    /// The board id.
    pub id: String,
    /// Its register table.
    pub table: StrictTable,
    /// Its constant reads.
    pub fixed: Vec<(u32, u32)>,
    /// Its start bits: addresses and the mask.
    pub self_clear: Vec<(Vec<u32>, u32)>,
}

fn parse_self_clear(model: &str) -> Option<(Vec<u32>, u32)> {
    let rest = model.strip_prefix("self-clear:")?;
    let (addrs, mask) = rest.split_once(":0x")?;
    let addrs: Option<Vec<u32>> =
        addrs.split(',').map(|a| u32::from_str_radix(a.strip_prefix("0x")?, 16).ok()).collect();
    Some((addrs?, u32::from_str_radix(mask, 16).ok()?))
}

/// The embedded boards named in `only` (all if `None`) except those in `skip`; a board whose table cannot be loaded is left out.
#[must_use]
pub fn load_known(only: Option<&[String]>, skip: &[String]) -> Vec<Known> {
    embedded_ids()
        .into_iter()
        .filter(|id| only.is_none_or(|o| o.iter().any(|x| x == id)) && !skip.iter().any(|s| s == id))
        .filter_map(|id| {
            let b = embedded(id).ok()?;
            let table = b.load_table().ok()?;
            let self_clear = b.devices.iter().filter_map(|d| parse_self_clear(&d.model)).collect();
            Some(Known { id: id.to_owned(), table, fixed: b.fixed_reads.clone(), self_clear })
        })
        .collect()
}

/// Notes every known board's row for the proposal's address and, where the own model is only the default, adopts the first
/// model a known board has (grade I, still marked for review: it is another firmware's constant).
pub fn apply(p: &mut Proposal, known: &[Known]) {
    for k in known {
        let Some(e) = k.table.get(p.address) else { continue };
        if !e.access.allows(Kind::Read) {
            continue;
        }
        let access = format!(
            "{}{}",
            if e.access.allows(Kind::Read) { "r" } else { "" },
            if e.access.allows(Kind::Write) { "w" } else { "" }
        );
        p.borrowed.push(Borrowed {
            board: k.id.clone(),
            access,
            phase: e.phase.clone(),
            fixed: k.fixed.iter().find(|(a, _)| *a == p.address).map(|(_, v)| *v),
            self_clear: k.self_clear.iter().find(|(a, _)| a.contains(&p.address)).map(|(_, m)| *m),
        });
    }
    if p.borrowed.is_empty() {
        return;
    }
    if p.model == Model::Latch {
        let pick = p.borrowed.iter().find_map(|b| {
            b.self_clear
                .map(|m| (b.board.clone(), Model::SelfClear(m)))
                .or_else(|| b.fixed.map(|v| (b.board.clone(), Model::Fixed(v))))
        });
        if let Some((board, model)) = pick {
            p.model = model;
            p.source = format!("borrowed:{board}");
            p.needs_review = true;
        }
    }
    p.grade = 'I';
    let boards: Vec<&str> = p.borrowed.iter().map(|b| b.board.as_str()).collect();
    p.evidence.push_str(&format!(
        "; the same address has a read row in {} (match: address and read access)",
        boards.join(", ")
    ));
}
