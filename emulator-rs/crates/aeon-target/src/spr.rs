//! The SPR list of a core (`registers.spr_groups`): which special-purpose registers are known, and what reading or
//! writing each one does. An SPR that is not listed is not known to be harmless.

use serde_json::Value;

use crate::TargetError;
use crate::json::{self, Obj, fail, object, only_keys};
use crate::known::{Known, Tag};

/// What one access direction of an SPR does.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Effect {
    /// Nothing beyond the register value.
    Pure,
    /// Changes machine state (interrupts, caches, control flow, timers).
    SideEffect,
    /// No evidence either way. Counts as a side effect for anyone who must be safe.
    Unknown,
}

impl Effect {
    /// True unless the access is known to be pure (fail closed: unknown is a side effect).
    #[must_use]
    pub const fn is_side_effect(self) -> bool {
        !matches!(self, Self::Pure)
    }

    fn parse(text: &str, what: &str) -> Result<Self, TargetError> {
        match text {
            "pure" => Ok(Self::Pure),
            "side_effect" => Ok(Self::SideEffect),
            "unknown" => Ok(Self::Unknown),
            other => fail(format!("{what}: bad SPR effect `{other}`")),
        }
    }
}

/// One listed SPR.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SprEntry {
    /// SPR number.
    pub number: u32,
    /// Name.
    pub name: String,
    /// Group id.
    pub group: String,
    /// Effect of `mfspr`.
    pub read: Effect,
    /// Effect of `mtspr`.
    pub write: Effect,
    /// Evidence tag.
    pub tag: Tag,
}

fn entry(group: &str, value: &Value, what: &str) -> Result<SprEntry, TargetError> {
    let o = object(value, what)?;
    only_keys(o, &["number", "name", "read", "write", "tag", "evidence"], what)?;
    let number = o.get("number").and_then(json::addr_value).and_then(|n| u32::try_from(n).ok());
    let effect = |key: &str| Effect::parse(&json::req_str(o, key, what)?, what);
    Ok(SprEntry {
        number: number.ok_or_else(|| TargetError(format!("{what}: bad SPR number")))?,
        name: json::req_str(o, "name", what)?,
        group: group.to_owned(),
        read: effect("read")?,
        write: effect("write")?,
        tag: json::tag(o, what)?,
    })
}

fn group(value: &Value, what: &str, out: &mut Vec<SprEntry>) -> Result<(), TargetError> {
    let o: &Obj = object(value, what)?;
    only_keys(o, &["id", "description", "sprs"], what)?;
    let id = json::req_id(o, "id", what)?;
    for item in o.get("sprs").and_then(Value::as_array).map_or(&[][..], Vec::as_slice) {
        out.push(entry(&id, item, what)?);
    }
    Ok(())
}

/// Parse `registers.spr_groups` of a core object; unknown when absent or null.
pub(crate) fn parse(core: &Obj, what: &str) -> Result<Known<Vec<SprEntry>>, TargetError> {
    let Some(regs) = core.get("registers") else { return Ok(Known::Unknown) };
    let regs = object(regs, what)?;
    only_keys(regs, &["gpr_count", "flag", "spr_groups", "spr_rule"], what)?;
    let Some(groups) = regs.get("spr_groups").filter(|v| !v.is_null()) else { return Ok(Known::Unknown) };
    let mut out = Vec::new();
    for g in groups.as_array().ok_or_else(|| TargetError(format!("{what}: spr_groups is not a list")))? {
        group(g, what, &mut out)?;
    }
    let mut seen: Vec<u32> = out.iter().map(|e| e.number).collect();
    seen.sort_unstable();
    if seen.windows(2).any(|w| w.first() == w.get(1)) {
        return fail(format!("{what}: an SPR number is listed twice"));
    }
    Ok(Known::Known(out))
}
