//! Every register row the source lowering can emit (HDMI receivers 0 and 1, `DisplayPort` rx 1; every format, depth,
//! HDR, variable refresh, audio and scrambling state; the latch arms of the `lock` attach) is outside the refused spans or on
//! the reviewed list, and the span guard covers the lowered rows. Static: no firmware, no hardware.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::Board;
use emu_machine::events::{Schedule, check_lowered_row, check_lowered_schedule, check_row, check_schedule};
use emu_source::{
    Audio, AudioKind, DpLink, DpRate, Format, Hdr, SignalState, SourceFile, Timing, Vrr, VrrKind, dp_rows,
    embedded_map, hdmi_rows, latch_rows, lower_events,
};
use emu_testkit::repo_file;
use std::collections::BTreeMap;

const BOARD: &str = "dell-up2718q";

/// Every signal state the lowering can be asked for that varies the set of rows: format, depth, HDR, VRR, audio, scrambling.
fn battery() -> Vec<SignalState> {
    let mut out = Vec::new();
    for timing in ["cta:16", "cta:95", "cta:97"] {
        for format in Format::ALL {
            for depth in [8u8, 10, 12, 16] {
                for hdr in Hdr::ALL {
                    for (kind, max_hz) in [(VrrKind::None, 0.0), (VrrKind::Freesync, 0.0), (VrrKind::Freesync, 144.0)] {
                        for audio in [AudioKind::None, AudioKind::Lpcm, AudioKind::Nonpcm] {
                            for scrambling in [false, true] {
                                let mut s = SignalState::new(Timing::named(timing, "t").unwrap());
                                s.format = *format;
                                s.depth = depth;
                                s.hdr = *hdr;
                                s.vrr = Vrr { kind, min_hz: 0.0, max_hz };
                                s.audio = Audio { kind: audio, channels: 2, rate_khz: 48 };
                                s.scrambling = scrambling;
                                out.push(s);
                            }
                        }
                    }
                }
            }
        }
    }
    out
}

/// Every address the lowering can emit, with what it is (the last meaning seen).
fn emitted() -> BTreeMap<u32, String> {
    let mut all = BTreeMap::new();
    for s in battery() {
        for rx in [0u8, 1] {
            if let Ok(h) = hdmi_rows(&s, rx) {
                for r in h.rows.iter().chain(&latch_rows(rx, &h.arms)) {
                    all.insert(r.address, format!("hdmi rx{rx}: {}", r.what));
                }
            }
        }
        for link in [DpLink { rate: DpRate::Hbr2, lanes: 4 }, DpLink { rate: DpRate::Hbr3, lanes: 2 }] {
            if let Ok(rows) = dp_rows(&s, &link) {
                for r in rows {
                    all.insert(r.address, format!("dp rx1: {}", r.what));
                }
            }
        }
    }
    all
}

#[test]
fn every_row_the_lowering_emits_is_on_the_reviewed_list_or_outside_the_spans() {
    let all = emitted();
    assert!(all.len() > 150, "the enumeration found {} rows", all.len());
    let refused: Vec<String> = all
        .iter()
        .filter(|(a, _)| check_lowered_row(BOARD, **a).is_err())
        .map(|(a, w)| format!("{a:#010x} {w}"))
        .collect();
    assert!(refused.is_empty(), "rows the source lowering emits inside a refused span, not reviewed: {refused:#?}");
}

/// The rows reviewed as `source-lowered-latch` are exactly rows the lowering emits: no stale or unrelated entry.
#[test]
fn the_source_lowered_latch_rows_are_all_emitted_by_the_lowering() {
    let path = repo_file("emulator-rs/data/boards/refused_spans_reviewed.json").unwrap();
    let doc: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    assert!(doc["reasons"]["source-lowered-latch"].is_string());
    let all = emitted();
    let mut n = 0;
    for (file, rows) in doc["reviewed"].as_object().unwrap() {
        for (row, why) in rows.as_object().unwrap() {
            if why == "source-lowered-latch" {
                n += 1;
                let a = u32::from_str_radix(row.trim_start_matches("0x"), 16).unwrap();
                assert!(all.contains_key(&a), "{file} {row}: listed but the lowering never emits it");
                assert!(check_row(BOARD, a).is_err(), "{row}: a request may not name a source-lowered latch row");
            }
        }
    }
    assert!(n > 0, "no source-lowered-latch row on the list");
}

fn board() -> Board {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    Board::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn lowered(port: &str, signal: &str) -> Schedule {
    let link = if port.starts_with("dp") { "dp" } else { "hdmi" };
    let text = format!(
        r#"{{"schema":"emu.source/1","board":"{BOARD}","devices":{{"d":{{"kind":"pc","link":"{link}"}}}},"ports":{{"{port}":"d"}},
        "signals":{{"s":{signal}}},"timeline":[{{"at":{{"ticks":0}},"do":"plug","port":"{port}","signal":"s"}}]}}"#
    );
    let f = SourceFile::parse(&text).unwrap();
    let map = embedded_map(BOARD).unwrap().unwrap();
    let json = lower_events(&f, &map).unwrap().events_json(&map.board);
    let b = board();
    Schedule::parse(&json, &b.id, &b.events).unwrap()
}

#[test]
fn the_lowered_schedules_pass_the_lowered_guard_and_the_hdmi_lock_rows_fail_the_request_guard() {
    let hdr = r#"{"timing":"cta:95","hdr":"hdr10","colorimetry":"bt2020","format":"ycbcr444","depth":10}"#;
    for (port, signal) in [("hdmi1", hdr), ("hdmi2", hdr), ("dp1", hdr), ("dp1", r#"{"timing":"cta:16","hdr":"hlg"}"#)]
    {
        let s = lowered(port, signal);
        check_lowered_schedule(BOARD, &s).unwrap_or_else(|e| panic!("{port} {signal}: {e}"));
    }
    // The same HDMI rows named by a request are refused: the lowering's exception is not a request's.
    let rich = r#"{"timing":"cta:16","hdr":"hdr10","vrr":{"kind":"freesync","min_hz":48,"max_hz":144},"audio":{"kind":"lpcm","channels":2,"rate_khz":48}}"#;
    let s = lowered("hdmi1", rich);
    check_lowered_schedule(BOARD, &s).unwrap();
    assert!(check_schedule(BOARD, &s).is_err(), "request path: the source-lowered latch rows stay refused");
}

#[test]
fn a_lowered_row_that_is_not_on_the_list_is_refused() {
    // 0xa02e6128 is handle 0x173094 (engine bank); a made-up neighbour that no lowering emits is not reviewed.
    let none = emitted();
    let spare = (0xA02E_6000u32..0xA02E_6200).find(|a| !none.contains_key(a) && check_lowered_row(BOARD, *a).is_err());
    let spare = spare.expect("the bank has rows the lowering never emits");
    let err = check_lowered_row(BOARD, spare).unwrap_err().to_string();
    assert!(err.contains("refused span"), "{err}");
    for mailbox in [0xA020_6600u32, 0xA020_67FC] {
        assert!(check_lowered_row(BOARD, mailbox).is_err(), "{mailbox:#x}: the mailbox is never an exception");
    }
    assert!(check_lowered_row(BOARD, 0xA020_1D00).is_err() || check_row(BOARD, 0xA020_1D00).is_err());
    assert!(check_lowered_row("ktc-m27p20p", 0xA02E_6128).is_err(), "only the board's own reviewed rows count");
}
