//! The `effects_start` request of `recipe_probe` (`firmware/recipes/gate_run.py`): what the machine records.

use crate::values::num;
use anyhow::Result;
use emu_machine::EffectsConfig;
use serde_json::{Map, Value};

pub(crate) fn config(q: &Map<String, Value>) -> Result<EffectsConfig> {
    let pair = |p: &Value| -> Result<(u32, u32)> { Ok((num(&p[0])?, num(&p[1])?)) };
    Ok(EffectsConfig {
        ranges: q
            .get("ranges")
            .and_then(Value::as_array)
            .map_or(&[][..], Vec::as_slice)
            .iter()
            .map(pair)
            .collect::<Result<_>>()?,
        reads_after: q.get("reads_after").map(pair).transpose()?,
        devices: q.get("devices").and_then(Value::as_bool).unwrap_or(false),
        tick_delta: q.get("tick_delta").and_then(Value::as_i64).and_then(|n| i32::try_from(n).ok()).unwrap_or(0),
    })
}
