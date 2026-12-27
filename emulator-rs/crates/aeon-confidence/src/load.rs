//! Parsing of `aeon.insn_confidence/1`.

use std::collections::HashMap;

use serde_json::Value;

use crate::{Ban, Confidence, DataError, Form, Gate, Tier};

fn err<T>(text: impl Into<String>) -> Result<T, DataError> {
    Err(DataError(text.into()))
}

fn text<'a>(value: &'a Value, key: &str) -> Result<&'a str, DataError> {
    value.get(key).and_then(Value::as_str).ok_or_else(|| DataError(format!("missing string `{key}`")))
}

fn tier(value: &str) -> Result<Tier, DataError> {
    Tier::parse(value).ok_or_else(|| DataError(format!("unknown tier `{value}`")))
}

fn ban(value: &Value) -> Result<Option<Ban>, DataError> {
    match value {
        Value::Null => Ok(None),
        Value::Object(_) => {
            Ok(Some(Ban { reason: text(value, "reason")?.to_owned(), reference: text(value, "ref")?.to_owned() }))
        }
        _ => err("`ban` is neither null nor an object"),
    }
}

fn gate(row: &Value) -> Result<Gate, DataError> {
    let Some(gate) = row.get("gate") else { return Ok(Gate::Unknown) };
    Ok(match text(gate, "status")? {
        "base" => Gate::Base,
        "not_accepted" => Gate::NotAccepted,
        "none" => Gate::Unknown,
        "option" => Gate::Option(text(gate, "option")?.to_owned()),
        other => return err(format!("unknown gate status `{other}`")),
    })
}

fn shapes(row: &Value) -> Vec<String> {
    let list = row.pointer("/evidence/shapes").and_then(Value::as_array);
    list.map(|items| items.iter().filter_map(|s| s.as_str().map(str::to_owned)).collect()).unwrap_or_default()
}

fn form(row: &Value) -> Result<Form, DataError> {
    let mnemonic = text(row, "mnemonic")?.to_owned();
    let mut boards = HashMap::new();
    for (board, value) in
        row.get("boards").and_then(Value::as_object).ok_or_else(|| DataError("missing `boards`".into()))?
    {
        boards.insert(board.clone(), tier(value.as_str().unwrap_or_default())?);
    }
    let length = row.get("length").and_then(Value::as_u64).and_then(|n| u8::try_from(n).ok());
    Ok(Form {
        length,
        tier: tier(text(row, "tier")?)?,
        boards,
        ban: ban(row.get("ban").unwrap_or(&Value::Null))?,
        gate: gate(row)?,
        shapes: shapes(row),
        mnemonic,
    })
}

pub(crate) fn parse(source: &str) -> Result<Confidence, DataError> {
    let doc: Value = serde_json::from_str(source).map_err(|e| DataError(e.to_string()))?;
    if text(&doc, "schema")? != "aeon.insn_confidence/1" {
        return err("unsupported schema");
    }
    let rows = doc.get("forms").and_then(Value::as_array).ok_or_else(|| DataError("missing `forms`".into()))?;
    if rows.is_empty() {
        return err("no forms");
    }
    let mut forms = HashMap::new();
    for row in rows {
        let parsed = form(row)?;
        if forms.contains_key(&parsed.mnemonic) {
            return err(format!("duplicate mnemonic `{}`", parsed.mnemonic));
        }
        forms.insert(parsed.mnemonic.clone(), parsed);
    }
    let mut aliases = HashMap::new();
    if let Some(map) = doc.get("aliases").and_then(Value::as_object) {
        for (name, target) in map {
            aliases.insert(name.clone(), target.as_str().ok_or_else(|| DataError("alias target".into()))?.to_owned());
        }
    }
    Ok(Confidence { reference_board: text(&doc, "reference_board")?.to_owned(), forms, aliases })
}
