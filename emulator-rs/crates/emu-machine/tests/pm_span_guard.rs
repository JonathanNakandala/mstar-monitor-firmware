//! No NEW committed register-sidecar row may land in a refused span (HDCP mailbox
//! bank 0x1033, the Secure R2 doorbell, interrupt and release registers, the unmapped HDMI/DP engine banks 0x1702 and 0x1730).
//!
//! The spans are RIU handles in `data/boards/refused_spans.json`; a handle h is the application byte
//! `0xA0000000 + 2h - (h & 1)` (the accessor `emu_devices::scenario::addressing::handle_byte`). Rows that already existed are
//! listed in `data/boards/refused_spans_reviewed.json`. Every listed row is `reviewed: kept
//! (emulator latch)` with a reason category; the Secure R2 release row and the LG pair were dropped or
//! kept only where the firmware itself touches them (see that file).
//! Static data only: nothing here touches hardware.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use serde_json::Value;
use std::collections::BTreeSet;
use std::path::PathBuf;

fn boards() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../data/boards")
}

fn json(path: &PathBuf) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()))).unwrap()
}

fn hex(s: &str) -> u32 {
    u32::from_str_radix(s.trim_start_matches("0x"), 16).unwrap_or_else(|e| panic!("{s}: {e}"))
}

fn byte(handle: u32) -> u32 {
    0xA000_0000 + 2 * handle - (handle & 1)
}

/// Byte ranges (inclusive) of the refused spans.
fn spans() -> Vec<(u32, u32, String)> {
    let doc = json(&boards().join("refused_spans.json"));
    doc["spans"]
        .as_array()
        .unwrap()
        .iter()
        .map(|s| {
            (
                byte(hex(s["start"].as_str().unwrap())),
                byte(hex(s["end"].as_str().unwrap()) - 1),
                s["role"].as_str().unwrap().to_string(),
            )
        })
        .collect()
}

fn in_span(spans: &[(u32, u32, String)], addr: u32) -> Option<&str> {
    spans.iter().find(|(lo, hi, _)| (*lo..=*hi).contains(&addr)).map(|s| s.2.as_str())
}

/// Every register table: the sidecars and the Dell base table, as (path relative to data/boards, rows).
fn tables() -> Vec<(String, Vec<u32>)> {
    let mut paths: Vec<PathBuf> = std::fs::read_dir(boards().join("registers"))
        .unwrap()
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.extension().is_some_and(|x| x == "json"))
        .collect();
    paths.push(boards().join("dell-up2718q/registers.json"));
    paths.sort();
    paths
        .iter()
        .map(|p| {
            let rel = p.strip_prefix(boards()).unwrap().to_string_lossy().replace('\\', "/");
            (rel, json(p).as_object().unwrap().keys().filter(|k| k.starts_with("0x")).map(|k| hex(k)).collect())
        })
        .collect()
}

#[test]
fn no_new_row_in_a_refused_span() {
    let spans = spans();
    let reviewed = json(&boards().join("refused_spans_reviewed.json"));
    let mut known = 0;
    let mut fresh = Vec::new();
    for (file, rows) in tables() {
        let ok: BTreeSet<u32> =
            reviewed["reviewed"][&file].as_object().map(|a| a.keys().map(|v| hex(v)).collect()).unwrap_or_default();
        for addr in rows {
            if let Some(role) = in_span(&spans, addr) {
                if ok.contains(&addr) {
                    known += 1;
                } else {
                    fresh.push(format!("{file} {addr:#010x} ({role})"));
                }
            }
        }
    }
    let listed: usize = reviewed["reviewed"].as_object().unwrap().values().map(|v| v.as_object().unwrap().len()).sum();
    eprintln!(
        "pm_span_guard: {known} committed rows sit in refused spans, all reviewed (status: {}); {listed} rows listed",
        reviewed["status"]
    );
    assert_eq!(reviewed["status"], "reviewed: kept (emulator latch)");
    assert!(
        fresh.is_empty(),
        "new register rows inside a refused span; review them, then add to refused_spans_reviewed.json: {fresh:#?}"
    );
}

#[test]
fn the_reviewed_list_only_names_rows_in_spans() {
    let spans = spans();
    let reviewed = json(&boards().join("refused_spans_reviewed.json"));
    let reasons = reviewed["reasons"].as_object().unwrap();
    for (file, rows) in reviewed["reviewed"].as_object().unwrap() {
        for (r, why) in rows.as_object().unwrap() {
            assert!(reasons.contains_key(why.as_str().unwrap()), "{file} {r}: unknown reason category");
            let addr = hex(r);
            assert!(
                in_span(&spans, addr).is_some(),
                "{file} {addr:#010x} is not in a refused span: drop it from the reviewed list"
            );
        }
    }
}

#[test]
fn the_dropped_rows_stay_dropped() {
    // The LG pair (grade U, write-only) was removed from lg-28mq780.
    let lg = tables().into_iter().find(|(f, _)| f == "registers/lg-28mq780.registers.json").unwrap().1;
    assert!(!lg.contains(&0xa02e_0438) && !lg.contains(&0xa02e_0439), "dropped rows are back in lg-28mq780");
}

#[test]
fn span_translation_matches_the_known_pairs() {
    // addressing.rs pairs and the protected-domains `cpu_alias` of the mailbox bank.
    assert_eq!(byte(0x17_3002), 0xA02E_6004);
    assert_eq!(byte(0x17_3003), 0xA02E_6005);
    assert_eq!(byte(0x17_0278), 0xA02E_04F0);
    assert_eq!(byte(0x10_3300), 0xA020_6600);
    assert_eq!(byte(0x10_33FF), 0xA020_67FD);
    assert_eq!(byte(0x10_0E80), 0xA020_1D00);
}
