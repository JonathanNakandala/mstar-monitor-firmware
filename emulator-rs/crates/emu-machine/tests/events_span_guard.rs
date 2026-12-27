//! Signal rows of an `emu.events/1` entry follow the refused-span list. No firmware.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::Board;
use emu_machine::events::{Entry, Schedule, check_lowered_schedule, check_row, check_schedule};
use emu_testkit::repo_file;
use serde_json::{Value, json};

const MAILBOX: u32 = 0xA020_6600; // handle 0x103300: first byte of the HDCP mailbox bank
const DOORBELL: u32 = 0xA020_0A88; // handle 0x100544: the Secure R2 doorbell
const ENGINE: u32 = 0xA02E_0400; // handle 0x170200: the HDMI/DP HDCP engine bank
const OUTSIDE: u32 = 0xA02C_1A80; // an ordinary receiver byte of the 4K60 rows

/// A row of the Dell HDMI lock sidecar from the reviewed list (attach these); None if the list has none left.
fn reviewed() -> Option<u32> {
    let path = repo_file("emulator-rs/data/boards/refused_spans_reviewed.json")?;
    let doc: Value = serde_json::from_str(&std::fs::read_to_string(path).ok()?).ok()?;
    let rows = &doc["reviewed"]["registers/dell-up2718q.hdmi_lock.registers.json"];
    let row =
        rows.as_array().and_then(|a| a[0].as_str()).or_else(|| rows.as_object()?.keys().next().map(String::as_str))?;
    u32::from_str_radix(row.trim_start_matches("0x"), 16).ok()
}

fn board() -> Board {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    Board::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn plug_name() -> String {
    let b = board();
    b.events
        .events
        .iter()
        .find(|(_, d)| d.effects.iter().any(|c| format!("{:?}", c.effect).contains("Signal { attach: true")))
        .map(|(n, _)| n.clone())
        .unwrap()
}

#[test]
fn the_check_refuses_the_banks_and_keeps_the_reviewed_rows() {
    for a in [MAILBOX, MAILBOX + 0x1fd, DOORBELL, ENGINE] {
        let e = check_row("dell-up2718q", a).expect_err(&format!("{a:#x}")).to_string();
        assert!(e.contains("refused span"), "{a:#x}: {e}");
    }
    if let Some(r) = reviewed() {
        assert!(check_row("dell-up2718q", r).is_ok(), "the reviewed list is the exception list");
    }
    assert!(check_row("dell-up2718q", OUTSIDE).is_ok());
    assert!(
        check_row("ktc-m27p20p", 0xA020_6780).is_err(),
        "a mailbox row is no exception even on its own board's list"
    );
    assert!(check_row("dell-up2718q", 0xA020_6600).is_err(), "the Dell base table's reviewed rows are not exceptions");
    for a in [0u32, 0x9fff_ffff, 0xA100_0000, u32::MAX] {
        assert!(check_row("dell-up2718q", a).is_err(), "{a:#x}: outside the register window");
    }
}

fn schedule(rows: &Value) -> Schedule {
    let b = board();
    let doc = json!({"schema": "emu.events/1", "events": [{"at": {"insns": 10}, "event": plug_name(), "rows": rows}]});
    Schedule::parse(&doc.to_string(), &b.id, &b.events).unwrap()
}

#[test]
fn a_request_schedule_with_a_row_in_a_refused_span_is_refused_and_the_parser_stays_plain() {
    let bad = schedule(&json!([[OUTSIDE, 1], [MAILBOX, 1]]));
    let err = check_schedule("dell-up2718q", &bad).unwrap_err().to_string();
    assert!(err.contains("refused span") && err.contains("entry 0"), "{err}");
    assert!(check_schedule("dell-up2718q", &schedule(&json!([[OUTSIDE, 1]]))).is_ok());
    if let Some(r) = reviewed() {
        assert!(check_schedule("dell-up2718q", &schedule(&json!([[OUTSIDE, 1], [r, 1]]))).is_ok());
    }
    let none = Schedule::new(vec![Entry {
        clock: emu_machine::events::Clock::Insns,
        at: 1,
        event: plug_name(),
        payload: None,
        rows: None,
    }]);
    assert!(check_schedule("dell-up2718q", &none).is_ok(), "an entry without rows has nothing to check");
}

#[test]
fn a_lowered_schedule_follows_the_same_spans() {
    // Rows the source lowering computed are refused in a span unless reviewed (including `source-lowered-latch`).
    let bad = schedule(&json!([[OUTSIDE, 1], [MAILBOX, 1]]));
    let err = check_lowered_schedule("dell-up2718q", &bad).unwrap_err().to_string();
    assert!(err.contains("refused span") && err.contains("entry 0"), "{err}");
    let unreviewed = schedule(&json!([[ENGINE, 1]]));
    assert!(check_lowered_schedule("dell-up2718q", &unreviewed).is_err());
    assert!(check_lowered_schedule("dell-up2718q", &schedule(&json!([[OUTSIDE, 1], [0xA02E_6128u32, 1]]))).is_ok());
    assert!(check_schedule("dell-up2718q", &schedule(&json!([[0xA02E_6128u32, 1]]))).is_err(), "not for a request");
}
