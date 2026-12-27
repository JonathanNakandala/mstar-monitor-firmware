//! Scoring a set of functions on one board: classify, propagate call classes, gather facts, resolve rungs, grade.

use std::collections::BTreeMap;

use aeon_confidence::Tier;
use serde_json::{Value, json};

use crate::classify::{Class, Classified, Env, classify};
use crate::ctx::Ctx;
use crate::evidence::{self, Evidence, RungRecord};
use crate::facts::{self, Insns};
use crate::grade::{Facts, Flag, Gone, Grade, Rung, grade};
use crate::item::Item;
use crate::record::{self, Parts};

/// A function to score.
#[derive(Clone, Debug)]
pub struct Function {
    /// Name (the key in the record and in the evidence file).
    pub name: String,
    /// Its instructions.
    pub items: Vec<Item>,
}

/// One scored function.
#[derive(Clone, Debug)]
pub struct Scored {
    /// Name.
    pub name: String,
    /// The grade.
    pub grade: Grade,
    /// The grade the function could reach with every rung passing and the flag it needs (not a grade).
    pub ceiling: Grade,
    /// The class used.
    pub class: Class,
    /// The record.
    pub json: Value,
}

fn start_of(f: &Function) -> u32 {
    f.items.first().map_or(0, |i| i.addr)
}

fn size_of(f: &Function) -> u32 {
    f.items.last().map_or(0, |i| i.addr + u32::from(i.len)) - start_of(f)
}

/// The class of each function after call propagation: a direct call to a scored function takes its class.
fn effective_classes(funcs: &[Function], base: &[Classified]) -> Vec<Class> {
    let mut class: Vec<Class> = base.iter().map(|c| c.class).collect();
    let starts: BTreeMap<u32, usize> = funcs.iter().enumerate().map(|(i, f)| (start_of(f), i)).collect();
    loop {
        let mut changed = false;
        for (i, c) in base.iter().enumerate() {
            let callee = c.calls.iter().filter_map(|t| starts.get(t)).filter_map(|j| class.get(*j)).max().copied();
            if let (Some(callee), Some(mine)) = (callee, class.get_mut(i))
                && callee > *mine
            {
                *mine = callee;
                changed = true;
            }
        }
        if !changed {
            return class;
        }
    }
}

/// Required rung records, in order 1..=8, resolved against the evidence.
fn rung_records(ev: &Evidence, name: &str, class: Class, callable: bool, tier_gate: RungRecord) -> Vec<RungRecord> {
    let get = |n: usize| ev.rung(name, n);
    let covered = |other: usize| get(other).is_some_and(|r| r.rung == Rung::Pass);
    let mut out = vec![tier_gate];
    for n in 1..=8 {
        let found = get(n);
        let variant = ev.subject(name).slot(n).1;
        let rec = match (found, n) {
            (Some(r), _) => r,
            (None, 4 | 5) if covered(9 - n) => evidence::not_applicable("no record; the other of rung 4 and 5 passed"),
            (None, 6) => evidence::not_applicable("optional, never decides a letter"),
            (None, 7) if class == Class::Pure => evidence::not_applicable("not required for class pure"),
            (None, 8) if !callable => evidence::not_applicable("not manager-callable"),
            (None, _) => evidence::missing(Gone::Input),
        };
        out.push(match variant {
            Some(v) => rec.with_variant(v),
            None => rec,
        });
    }
    out
}

fn tier_gate(insns: &Insns, flag: Flag, hash: &str) -> RungRecord {
    let within =
        insns.hist.iter().take(5).enumerate().filter(|(i, _)| *i <= flag.admits() as usize).map(|(_, n)| n).sum();
    let ok = insns.max_tier <= flag.admits() && insns.banned.is_empty();
    evidence::computed(ok, hash, (within, insns.count))
}

fn needed_flag(tier: Tier) -> Flag {
    match tier {
        Tier::T0 => Flag::Off,
        Tier::T1 => Flag::T1,
        _ => Flag::T2,
    }
}

/// Everything shared by the functions of one run.
pub struct Run<'a> {
    /// The board context.
    pub ctx: &'a Ctx,
    /// The recorded evidence (may be empty).
    pub ev: &'a Evidence,
    /// The unconfirmed flag of the build.
    pub flag: Flag,
}

fn score_one(run: &Run, f: &Function, base: &Classified, static_class: Class) -> Scored {
    let (ctx, ev) = (run.ctx, run.ev);
    let insns = facts::collect(&f.items, ctx);
    let key = ev.key_for(&f.name, start_of(f));
    let declared = ev.declared_class(&key);
    let class = match (declared, base.complete) {
        (Some(d), _) => Some(d.max(static_class)),
        (None, true) => Some(static_class),
        (None, false) => None,
    };
    let used = class.unwrap_or(Class::Mmio);
    let callable = ev.manager_callable(&key);
    let recs = rung_records(ev, &key, used, callable, tier_gate(&insns, run.flag, &ctx.tiers_hash));
    let states: [Rung; 9] = std::array::from_fn(|i| recs.get(i).map_or(Rung::Missing(Gone::Input), |r| r.rung));
    let tiers_stale = ev.tiers_hash.as_ref().is_some_and(|h| *h != ctx.tiers_hash);
    let mut facts = Facts {
        class,
        manager_callable: callable,
        max_tier: insns.max_tier,
        banned_used: insns.banned.len(),
        unseen: insns.unseen.len(),
        unseen_reasoned: insns.unseen.iter().filter(|u| !u.reason.is_empty()).count(),
        flag: run.flag,
        tiers_stale,
        inputs: ev.toolchain.is_some() && !f.items.is_empty(),
        rungs: states,
    };
    let result = grade(&facts);
    facts.rungs = [Rung::Pass; 9];
    facts.flag = needed_flag(insns.max_tier);
    facts.inputs = true;
    facts.tiers_stale = false;
    facts.class = class.or(Some(Class::Mmio));
    let ceiling = grade(&facts).0;
    let parts = Parts {
        name: &f.name,
        span: (start_of(f), size_of(f)),
        class: used,
        classified: base,
        manager_callable: callable,
        insns: &insns,
        rungs: recs.into_iter().map(|r| r.json).collect(),
        states,
        silicon: ev.silicon(&key),
        subject: ev.subject(&key).name(),
        grade: result.clone(),
        unknowns: &ctx.unknowns,
    };
    Scored { name: f.name.clone(), grade: result.0, ceiling, class: used, json: record::function(&parts) }
}

/// Score `funcs` and build the whole `aeon.confidence_score/1` record.
#[must_use]
pub fn score(run: &Run, funcs: &[Function]) -> (Vec<Scored>, Value) {
    let env = Env { windows: &run.ctx.windows, sprs: &run.ctx.sprs, link: run.ctx.link };
    let base: Vec<Classified> = funcs.iter().map(|f| classify(&f.items, &env)).collect();
    let classes = effective_classes(funcs, &base);
    let scored: Vec<Scored> =
        funcs.iter().zip(&base).zip(&classes).map(|((f, b), c)| score_one(run, f, b, *c)).collect();
    let doc = document(run, funcs, &scored);
    (scored, doc)
}

fn tally<'a>(grades: impl Iterator<Item = &'a Grade>) -> Value {
    let mut counts = BTreeMap::new();
    for g in grades {
        *counts.entry(g.letter()).or_insert(0usize) += 1;
    }
    json!(counts)
}

fn document(run: &Run, funcs: &[Function], scored: &[Scored]) -> Value {
    let (ctx, ev) = (run.ctx, run.ev);
    let toolchain = ev.toolchain.clone().map_or(
        json!({"id": "unknown", "flags": "", "container_image_id": null}),
        |t| json!({"id": t.id, "flags": t.flags, "container_image_id": t.image}),
    );
    let mut forms: Vec<&str> = scored
        .iter()
        .flat_map(|s| s.json.get("admitted_unconfirmed").and_then(Value::as_array).into_iter().flatten())
        .filter_map(|a| a.get("mnemonic").and_then(Value::as_str))
        .collect();
    forms.sort_unstable();
    forms.dedup();
    let functions: serde_json::Map<String, Value> = scored.iter().map(|s| (s.name.clone(), s.json.clone())).collect();
    let worst = scored.iter().map(|s| s.grade).max().map(Grade::letter);
    json!({
        "schema": "aeon.confidence_score/1",
        "board": ctx.board,
        "toolchain": toolchain,
        "tiers_file_hash": ctx.tiers_hash,
        "unconfirmed_flag": run.flag.name(),
        "unconfirmed_forms": forms,
        "functions": functions,
        "summary": {
            "functions": funcs.len(),
            "grades": tally(scored.iter().map(|s| &s.grade)),
            "worst": worst,
            "static_ceiling": tally(scored.iter().map(|s| &s.ceiling)),
            "classes": tally_classes(scored),
        },
    })
}

fn tally_classes(scored: &[Scored]) -> Value {
    let mut counts = BTreeMap::new();
    for s in scored {
        *counts.entry(s.class.name()).or_insert(0usize) += 1;
    }
    json!(counts)
}
