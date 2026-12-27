//! The shared layout policy file (`mstarfw/data/layout_policy/*.json`).

use serde_json::{Map, Value};

/// Why a policy was refused.
#[derive(Debug, thiserror::Error)]
#[error("{0}")]
pub struct PolicyError(pub String);

/// `(start, end, label)`, end exclusive.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Range {
    /// First byte.
    pub start: i64,
    /// One past the last.
    pub end: i64,
    /// Why.
    pub label: String,
}

/// The parts of a policy the flasher uses.
#[derive(Debug, Clone)]
pub struct Policy {
    /// Family name.
    pub family: String,
    /// Flash offset of the descriptor.
    pub descriptor_at: i64,
    /// Flash offset of the partition table.
    pub table_at: i64,
    /// Nothing below this is ever written.
    pub write_floor: i64,
    /// Never written.
    pub refuse: Vec<Range>,
    /// Carried from the chip.
    pub locked_span: Vec<Range>,
    /// Written after everything else.
    pub commit_last: Vec<Range>,
}

const SCHEMAS: [&str; 2] = ["mstarfw.layout-policy/1", "mstarfw.layout-policy/2"];

fn fail<T>(why: impl Into<String>) -> Result<T, PolicyError> {
    Err(PolicyError(why.into()))
}

fn hex(value: Option<&Value>) -> Result<i64, PolicyError> {
    let Some(text) = value.and_then(Value::as_str) else { return fail("an address is not a hex string") };
    let digits = text.trim().trim_start_matches("0x").trim_start_matches("0X");
    i64::from_str_radix(digits, 16).or_else(|_| fail(format!("not a hex address: {text:?}")))
}

fn ranges(policy: &Map<String, Value>, class: &str) -> Result<Vec<Range>, PolicyError> {
    let Some(list) = policy.get(class).and_then(Value::as_array) else {
        return fail(format!("layout policy lacks the list {class:?}"));
    };
    list.iter()
        .map(|r| {
            let Some(label) = r.get("label").and_then(Value::as_str) else { return fail("a range lacks its label") };
            Ok(Range { start: hex(r.get("start"))?, end: hex(r.get("end"))?, label: label.to_owned() })
        })
        .collect()
}

impl Policy {
    /// Parse the policy text; `stem` (the file name without extension) names a version 1 family.
    ///
    /// # Errors
    /// [`PolicyError`] on anything `layout.load_policy` refuses, and on any missing or mistyped field.
    pub fn parse(text: &str, stem: &str) -> Result<Self, PolicyError> {
        let value: Value = serde_json::from_str(text).map_err(|e| PolicyError(e.to_string()))?;
        let Value::Object(mut policy) = value else { return fail("the layout policy is not an object") };
        let schema = policy.get("schema").and_then(Value::as_str).unwrap_or_default().to_owned();
        if !SCHEMAS.contains(&schema.as_str()) {
            return fail("unknown layout policy schema");
        }
        if schema.ends_with("/1") {
            for (key, default) in [
                ("descriptor_at", Value::from("0x10000")),
                ("table_at", Value::from("0x32080")),
                ("write_floor", Value::from("0x30000")),
                ("chip", Value::Null),
                ("image_kind", Value::Null),
                ("levels_allowed", Value::from(vec!["L0"])),
                ("family", Value::from(stem)),
            ] {
                policy.entry(key).or_insert(default);
            }
        }
        for key in ["family", "descriptor_at", "table_at", "write_floor", "chip", "image_kind", "levels_allowed"] {
            if !policy.contains_key(key) {
                return fail(format!("layout policy v2 lacks '{key}'"));
            }
        }
        if let Some(chip) = policy.get("chip").filter(|c| !c.is_null())
            && (chip.get("jedec").is_none() || chip.get("size").is_none())
        {
            return fail("chip must be null or have jedec and size");
        }
        let locked = policy.get("locked-span").and_then(Value::as_array);
        if locked.into_iter().flatten().any(|r| r.get("relocated_by").is_some_and(|v| !v.is_string())) {
            return fail("relocated_by must be a string naming how the span moves");
        }
        let write_floor = hex(policy.get("write_floor"))?;
        let refuse = ranges(&policy, "refuse")?;
        if !refuse.iter().any(|r| r.start <= 0 && write_floor <= r.end) {
            return fail("no refuse range covers [0, write_floor)");
        }
        Ok(Self {
            family: policy.get("family").and_then(Value::as_str).unwrap_or(stem).to_owned(),
            descriptor_at: hex(policy.get("descriptor_at"))?,
            table_at: hex(policy.get("table_at"))?,
            write_floor,
            locked_span: ranges(&policy, "locked-span")?,
            commit_last: ranges(&policy, "commit-last")?,
            refuse,
        })
    }
}
