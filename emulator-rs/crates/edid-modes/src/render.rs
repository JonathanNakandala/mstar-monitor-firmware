//! The readable tables, made from the JSON document so the two cannot differ.

// Indexing a `serde_json::Value` by name gives null when the name is absent; it cannot panic.
#![allow(clippy::indexing_slicing)]

use crate::mode::{Listed, compact};
use serde_json::Value;
use std::collections::BTreeMap;
use std::fmt::Write as _;

fn s(v: &Value) -> &str {
    v.as_str().unwrap_or("-")
}

fn arr(v: &Value) -> &[Value] {
    v.as_array().map_or(&[], Vec::as_slice)
}

/// `3840x2160@60 (4:2:0 only)` back to its key.
fn key(m: &str) -> Option<Listed> {
    let (mode, note) = m.split_once(' ').map_or((m, false), |(a, _)| (a, true));
    let (size, rate) = mode.split_once('@')?;
    let interlaced = size.ends_with('i');
    let (w, h) = size.trim_end_matches('i').split_once('x')?;
    Some(((w.parse().ok()?, h.parse().ok()?, interlaced, rate.parse().ok()?), note))
}

fn mode_text(edid: &Value) -> String {
    compact(&arr(&edid["modes"]).iter().filter_map(|m| key(s(m))).collect::<Vec<_>>())
}

fn features(e: &Value) -> String {
    let mut out = Vec::new();
    if !e["hdr"].is_null() {
        let peak = e["hdr"]["max_nits"].as_f64().map_or(String::new(), |n| format!(" {n:.0}"));
        out.push(format!("HDR{peak}"));
    }
    if let Some(v) = e["range_limits"]["v_hz"].as_array() {
        out.push(format!(
            "range {}-{} Hz",
            v.first().map_or(0, |x| x.as_u64().unwrap_or(0)),
            v.get(1).map_or(0, |x| x.as_u64().unwrap_or(0))
        ));
    }
    if let Some(v) = e["amd_vrr_hz"].as_array() {
        out.push(format!(
            "AMD VRR {}-{}",
            v.first().map_or(0, |x| x.as_u64().unwrap_or(0)),
            v.get(1).map_or(0, |x| x.as_u64().unwrap_or(0))
        ));
    }
    if e["checksums_ok"] == false {
        out.push("bad extension checksum".to_owned());
    }
    out.join(", ")
}

/// Rows of one image, merged where everything shown is equal.
fn rows(doc: &Value, fw: &Value) -> Vec<[String; 4]> {
    let mut merged: BTreeMap<(u8, String, String, String), Vec<String>> = BTreeMap::new();
    for r in arr(&fw["edids"]) {
        if s(&r["origin"]) == "generic-sample" {
            continue;
        }
        let e = &doc["edids"][s(&r["sha256"])];
        let product = format!("{} {} {}", s(&e["manufacturer"]), s(&e["product"]), e["name"].as_str().unwrap_or(""));
        let (rank, ports) = if arr(&r["ports"]).is_empty() {
            let other = if s(&r["origin"]) == "other-maker" { ", maker id of another firm" } else { "" };
            let why = if fw["port_profile"].is_null() { "socket not assigned" } else { "not in the port table" };
            let place = r["partition"].as_str().map_or(String::new(), |p| format!(", in partition {p}"));
            (1, vec![format!("{} ({why}{other}{place})", s(&r["interface"]["type"]))])
        } else {
            let p = arr(&r["ports"])
                .iter()
                .map(|p| format!("{}: {} [{}]", s(&p["port"]), s(&p["variant"]), s(&p["confidence"])));
            (0, p.collect())
        };
        for port in ports {
            let k = (rank, port, features(e), mode_text(e));
            let v = merged.entry(k).or_default();
            if !v.contains(&product) {
                v.push(product.clone());
            }
        }
    }
    merged.into_iter().map(|((_, port, feat, modes), products)| [port, products.join("; "), feat, modes]).collect()
}

fn table_text(doc: &Value, fw: &Value) -> String {
    let at = &fw["recognition_table"];
    if at.is_null() {
        return "Recognition table: none located.".to_owned();
    }
    let records = arr(&doc["recognition_tables"][s(&at["table"])]["records"]);
    let mut list: Vec<Listed> = records
        .iter()
        .filter_map(|r| {
            let n = |k: &str| r[k].as_u64().map(|v| v as u32);
            Some((
                (n("width")?, n("height")?, r["interlaced"] == true, r["refresh_hz"].as_f64()?.round() as u32),
                false,
            ))
        })
        .collect();
    list.sort_by_key(|k| (std::cmp::Reverse((u64::from(k.0.0) * u64::from(k.0.1), k.0.0)), k.0.2, k.0.3));
    list.dedup();
    let odd = records.iter().filter(|r| r["self_consistent"] == false).count();
    format!(
        "Recognition table (what the firmware names on arrival; **not** advertised): {} records at offset {:#x}, {} distinct size and rate pairs, {odd} record(s) whose numbers disagree.\n\n<details><summary>modes</summary>\n\n{}\n\n</details>",
        records.len(),
        at["offset"].as_u64().unwrap_or(0),
        list.len(),
        compact(&list)
    )
}

/// The Markdown summary: one section per monitor, one table per distinct result among its images.
#[must_use]
pub fn markdown(doc: &Value) -> String {
    let mut groups: Vec<(String, String, Vec<String>)> = Vec::new();
    for fw in arr(&doc["firmwares"]) {
        let mut body = String::new();
        let found = rows(doc, fw);
        let samples = arr(&fw["edids"]).iter().filter(|r| s(&r["origin"]) == "generic-sample").count();
        if found.is_empty() {
            let _ = writeln!(body, "No product EDID in what was scanned ({samples} sample EDIDs).\n");
        } else {
            let _ = writeln!(body, "| input | product | features | modes advertised |\n|---|---|---|---|");
            for r in found {
                let _ = writeln!(body, "| {} |", r.join(" | "));
            }
            let _ = writeln!(body, "\n{samples} sample EDIDs are not listed (they are in the JSON).\n");
        }
        if s(&fw["scanned"]) == "application" {
            let _ = writeln!(body, "{}\n", table_text(doc, fw));
        }
        for p in arr(&fw["screened"]) {
            let _ = writeln!(
                body,
                "Partition {}: {} EDIDs, searched outside {} excluded runs; nothing else in it was decoded.\n",
                s(&p["partition"]),
                p["edids_found"],
                arr(&p["excluded"]).len()
            );
        }
        for p in arr(&fw["not_read"]) {
            let _ = writeln!(
                body,
                "Partition {} ({} bytes) not read: {}.\n",
                s(&p["partition"]),
                p["length"],
                s(&p["reason"])
            );
        }
        let image = format!("{} ({})", s(&fw["version"]), s(&fw["kind"]));
        let monitor = s(&fw["monitor"]).to_owned();
        match groups.iter_mut().find(|g| g.0 == monitor && g.1 == body) {
            Some(g) => g.2.push(image),
            None => groups.push((monitor, body, vec![image])),
        }
    }
    let mut out = String::new();
    let mut last = String::new();
    for (monitor, body, images) in groups {
        if monitor != last {
            let _ = writeln!(out, "## {monitor}\n");
            last = monitor;
        }
        let _ = writeln!(out, "Images: {}\n\n{body}", images.join(", "));
    }
    out
}
