//! Unit tests: one module per rule family.

mod cases;
mod classify_rules;
mod fail_closed;
mod shared_names;
mod subjects;
mod tail_jumps;
mod target_data;

use std::path::PathBuf;

use crate::Ctx;
use crate::classify::{Classified, Env, classify};
use crate::listing;

/// The repository root (two levels above the crate directory, then the workspace root's parent).
pub(crate) fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

pub(crate) fn dell() -> Ctx {
    Ctx::load(&root(), "dell-up2718q").expect("dell-up2718q loads")
}

/// Classify instruction text (one instruction per line, starting at 0x1000).
pub(crate) fn class_of(ctx: &Ctx, text: &str) -> Classified {
    let env = Env { windows: &ctx.windows, sprs: &ctx.sprs, link: ctx.link };
    classify(&listing::parse(0x1000, text), &env)
}

pub(crate) fn kinds(c: &Classified) -> Vec<&'static str> {
    c.reasons.iter().map(|r| r.kind).collect()
}
