//! The optional `hooks.pm_xdata` list of a profile (additive): XDATA bytes of the standby CPU that the application reads
//! through the PM bridge (`hooks.pm_read`) and that the board has no PM firmware to answer. Each row is
//! `{"address", "value", "grade", "evidence"}`; the grade is `C`, `I` or `U` and the evidence a non-empty text naming the code that
//! reads the byte. A row with another key, no grade or no evidence is an error naming its path.

use super::json::{Obj, Res, obj, only, req_num, text};

/// `(XDATA address, byte)` pairs.
pub(super) fn pm_xdata_of(o: &Obj) -> Res<Vec<(u32, u8)>> {
    let Some(v) = o.get("pm_xdata").filter(|v| !v.is_null()) else { return Ok(Vec::new()) };
    let rows = v.as_array().ok_or("$.hooks.pm_xdata: expected an array")?;
    let mut out = Vec::new();
    for (i, row) in rows.iter().enumerate() {
        let path = format!("$.hooks.pm_xdata[{i}]");
        let r = obj(row, &path)?;
        only(r, &path, &["address", "value", "grade", "evidence"])?;
        if !["C", "I", "U"].contains(&text(r, "grade", &path)?.as_str()) {
            return Err(format!("{path}.grade: C, I or U"));
        }
        if text(r, "evidence", &path)?.trim().is_empty() {
            return Err(format!("{path}.evidence: name the code that reads this byte"));
        }
        let byte = u8::try_from(req_num(r, "value", &path)?).map_err(|_| format!("{path}.value: one byte"))?;
        out.push((req_num(r, "address", &path)?, byte));
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used)]
    use super::*;
    use serde_json::json;

    fn of(v: &serde_json::Value) -> Res<Vec<(u32, u8)>> {
        pm_xdata_of(json!({ "pm_xdata": v }).as_object().unwrap())
    }

    #[test]
    fn a_graded_row_parses_and_a_bad_one_names_its_path() {
        let ok = json!([{"address": "0x5f97", "value": "0x10", "grade": "I", "evidence": "code"}]);
        assert_eq!(of(&ok).unwrap(), vec![(0x5f97, 0x10)]);
        let no_evidence = json!([{"address": 1, "value": 2, "grade": "I", "evidence": " "}]);
        assert!(of(&no_evidence).unwrap_err().contains("pm_xdata[0].evidence"));
        let big = json!([{"address": 1, "value": 256, "grade": "C", "evidence": "x"}]);
        assert!(of(&big).unwrap_err().contains("one byte"));
        let grade = json!([{"address": 1, "value": 2, "grade": "Z", "evidence": "x"}]);
        assert!(of(&grade).is_err());
        assert!(pm_xdata_of(json!({}).as_object().unwrap()).unwrap().is_empty());
    }
}
