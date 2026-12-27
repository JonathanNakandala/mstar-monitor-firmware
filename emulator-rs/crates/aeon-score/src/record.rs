//! Building the `aeon.confidence_score/1` JSON of one function from its facts.

use serde_json::{Value, json};

use crate::classify::{Class, Classified};
use crate::facts::Insns;
use crate::grade::{Cap, Grade, Rung};

/// The mandatory limits.
pub const MANDATORY: [&str; 7] = [
    "model-vs-model",
    "simulator-not-silicon",
    "common-mode-tables",
    "t0-from-emulated-stock",
    "mnemonic-level-tier",
    "no-timing",
    "no-mmio-validation",
];

/// How many class reasons go into the record (the count is always given).
const REASON_LIMIT: usize = 16;

/// Everything one function record needs.
pub struct Parts<'a> {
    /// Name.
    pub name: &'a str,
    /// Start address and size.
    pub span: (u32, u32),
    /// Class (the strictest wins; `Mmio` when undetermined).
    pub class: Class,
    /// Class reasons.
    pub classified: &'a Classified,
    /// Manager callable.
    pub manager_callable: bool,
    /// Instruction facts.
    pub insns: &'a Insns,
    /// Rung records, index 0 to 8.
    pub rungs: Vec<Value>,
    /// The rung states, same order.
    pub states: [Rung; 9],
    /// Silicon record.
    pub silicon: Value,
    /// Subject of the evidence: `built` or `stock`.
    pub subject: &'a str,
    /// Grade and caps.
    pub grade: (Grade, Vec<Cap>),
    /// Target facts that were unknown (limit ids).
    pub unknowns: &'a [String],
}

/// The limits of a function: the mandatory ones plus those the facts add.
#[must_use]
pub fn limits(p: &Parts) -> Vec<String> {
    let mut out: Vec<String> = MANDATORY.iter().map(|s| (*s).to_owned()).collect();
    if p.insns.board_unverified {
        out.push("board-tier-unverified".to_owned());
    }
    if !p.insns.unseen.is_empty() {
        out.push(format!("unseen-shapes:{}", p.insns.unseen.len()));
    }
    if !(p.states.get(4) == Some(&Rung::Pass) || p.states.get(5) == Some(&Rung::Pass)) {
        out.push("rung-4-5-missing".to_owned());
    }
    out.extend(p.unknowns.iter().cloned());
    out
}

/// The function object of the schema.
#[must_use]
pub fn function(p: &Parts) -> Value {
    let hist: serde_json::Map<String, Value> =
        ["T0", "T1", "T2", "T3", "T4"].iter().zip(p.insns.hist).map(|(k, v)| ((*k).to_owned(), json!(v))).collect();
    let rungs: serde_json::Map<String, Value> =
        p.rungs.iter().enumerate().map(|(i, r)| (i.to_string(), r.clone())).collect();
    let reasons: Vec<Value> = p
        .classified
        .reasons
        .iter()
        .take(REASON_LIMIT)
        .map(|r| json!({"kind": r.kind, "address": format!("{:#x}", r.addr), "detail": r.detail}))
        .collect();
    let unseen: Vec<Value> =
        p.insns.unseen.iter().map(|u| json!({"mnemonic": u.mnemonic, "shape": u.shape, "reason": u.reason})).collect();
    let admitted: Vec<Value> = p
        .insns
        .admitted
        .iter()
        .map(|a| json!({"mnemonic": a.mnemonic, "tier": a.tier.name(), "count": a.count}))
        .collect();
    json!({
        "address": format!("{:#x}", p.span.0),
        "size": p.span.1,
        "class": p.class.name(),
        "subject": p.subject,
        "manager_callable": p.manager_callable,
        "instruction_count": p.insns.count,
        "tier_histogram": hist,
        "max_tier": p.insns.max_tier.name(),
        "banned_used": p.insns.banned,
        "unseen_shapes": p.insns.unseen.len(),
        "unseen_shape_list": unseen,
        "admitted_unconfirmed": admitted,
        "class_reasons": reasons,
        "class_reason_count": p.classified.reasons.len(),
        "rungs": rungs,
        "idiom_ratio": null,
        "silicon_record": p.silicon,
        "grade": p.grade.0.letter(),
        "caps": p.grade.1.iter().map(|c| c.name()).collect::<Vec<_>>(),
        "limits": limits(p),
    })
}
