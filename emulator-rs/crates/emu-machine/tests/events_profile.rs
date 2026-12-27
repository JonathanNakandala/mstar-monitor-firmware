//! The `events` group of a profile and the `emu.events/1` schedule file. Parse rules and error texts only; no
//! firmware. Every error must name the path of the field.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_machine::{Board, Effect, KeyOp, embedded, embedded_ids};
use emu_testkit::repo_file;
use serde_json::{Value, json};

fn dell() -> Value {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn with_events(events: &Value) -> Value {
    let mut v = dell();
    v["events"] = json!({"status": "proposed", "events": events});
    v
}

fn parse_err(v: &Value) -> String {
    Board::parse(&v.to_string()).unwrap_err().to_string()
}

fn effect(extra: &Value) -> Value {
    let mut e =
        json!({"kind": "write", "address": "0xa0000100", "value": 1, "width": 1, "mode": "once", "reads": "fn 0x1"});
    for (k, v) in extra.as_object().unwrap() {
        if v.is_null() {
            e.as_object_mut().unwrap().remove(k)
        } else {
            e.as_object_mut().unwrap().insert(k.clone(), v.clone())
        };
    }
    json!({"e": {"what": "x", "effects": [e]}})
}

#[test]
fn the_dell_profile_defines_its_events_with_citations() {
    let b = Board::dell().unwrap();
    for name in ["source_plug_dp1", "source_unplug_dp1", "key_press_menu", "key_release_all"] {
        assert!(b.events.events.contains_key(name), "{name}");
    }
    for def in b.events.events.values() {
        assert!(def.effects.iter().all(|c| c.reads.len() > 20), "every effect cites the code that reads it");
    }
    let menu = &b.events.events["key_press_menu"].effects[0].effect;
    assert_eq!(*menu, Effect::Key { op: KeyOp::Or, value: 0x10 });
}

#[test]
fn a_profile_without_events_is_unchanged() {
    let mut v = dell();
    v.as_object_mut().unwrap().remove("events");
    let b = Board::parse(&v.to_string()).unwrap();
    assert!(b.events.events.is_empty() && b.status("events").is_none());
    for id in embedded_ids() {
        embedded(id).unwrap();
    }
}

#[test]
fn errors_name_the_field_and_the_bad_key() {
    let cases = [
        (effect(&json!({"kind": "poke"})), "$.events.events.e.effects[0].kind"),
        (effect(&json!({"colour": 1})), "unknown key \"colour\""),
        (effect(&json!({"reads": null})), "$.events.events.e.effects[0]: missing \"reads\""),
        (effect(&json!({"reads": " "})), "cite the firmware code"),
        (effect(&json!({"width": 3})), "$.events.events.e.effects[0].width"),
        (effect(&json!({"value": 256})), "does not fit 1 byte"),
        (effect(&json!({"mode": "sticky"})), "$.events.events.e.effects[0].mode"),
        (effect(&json!({"order": "middle"})), "$.events.events.e.effects[0].order"),
        (effect(&json!({"width": 2, "lane": 1})), "only for a width-1 write"),
        (effect(&json!({"address": "nope"})), "$.events.events.e.effects[0].address"),
        (json!({"Bad Name": {"what": "x", "effects": []}}), "lowercase letters"),
        (json!({"e": {"what": "x", "effects": []}}), "at least one effect"),
        (json!({"e": {"effects": [{"kind": "key", "op": "set", "value": 1, "reads": "r"}]}}), "missing \"what\""),
        (
            json!({"e": {"what": "x", "effects": [{"kind": "signal", "action": "attach", "set": "hdmi9", "reads": "r"}]}}),
            "$.events.events.e.effects[0].set",
        ),
    ];
    for (events, want) in cases {
        let err = parse_err(&with_events(&events));
        assert!(err.contains(want), "{err:?} should contain {want:?}");
    }
    let mut v = dell();
    v["events"] = json!({"status": "proposed", "evnts": {}});
    assert!(parse_err(&v).contains("$.events: unknown key \"evnts\""));
}

#[test]
fn lane_adds_to_the_address_and_an_extending_profile_inherits_no_events() {
    let v = with_events(&effect(&json!({"lane": 1, "address": "0xa0000100"})));
    let b = Board::parse(&v.to_string()).unwrap();
    assert!(matches!(b.events.events["e"].effects[0].effect, Effect::Write { address: 0xa000_0101, .. }));
    let ktc = embedded("ktc-m27p20p").unwrap();
    assert!(ktc.events.events["source_plug_dp1"].effects[0].reads.contains("on this board"));
    assert!(!ktc.events.events.contains_key("key_press_menu"), "the Dell's events are not inherited");
    assert!(embedded("hp-u28").unwrap().events.events.is_empty(), "hp-u28");
}

fn known() -> (String, emu_machine::Events) {
    let b = Board::dell().unwrap();
    (b.id.clone(), b.events)
}

#[test]
fn schedule_errors_name_the_entry() {
    let (id, ev) = known();
    let parse = |t: Value| Schedule::parse(&t.to_string(), &id, &ev).unwrap_err().to_string();
    let top = |events: Value| json!({"schema": "emu.events/1", "events": events});
    let e = parse(top(json!([{"at": {"ticks": 1}, "event": "teleport"}])));
    assert!(e.contains("$.events[0].event") && e.contains("key_press_menu"), "{e}");
    assert!(
        parse(top(json!([{"at": {"ticks": 1, "insns": 2}, "event": "key_press_menu"}]))).contains("$.events[0].at")
    );
    assert!(parse(top(json!([{"at": {"tick": 1}, "event": "key_press_menu"}]))).contains("unknown key \"tick\""));
    assert!(parse(top(json!([{"at": {"ticks": -1}, "event": "key_press_menu"}]))).contains("non-negative"));
    assert!(parse(top(json!([{"at": {"ticks": 1}, "event": "key_press_menu", "when": 1}]))).contains("\"when\""));
    assert!(parse(json!({"schema": "emu.events/2", "events": []})).contains("$.schema"));
    assert!(parse(json!({"schema": "emu.events/1", "board": "other", "events": []})).contains("$.board"));
    assert!(parse(json!({"schema": "emu.events/1", "events": [], "extra": 1})).contains("unknown key \"extra\""));
    assert!(Schedule::parse("{", &id, &ev).unwrap_err().to_string().contains("events file:"));
}

#[test]
fn a_schedule_is_sorted_by_time_and_keeps_file_order_for_ties() {
    let (id, ev) = known();
    let text = json!({"schema": "emu.events/1", "events": [
        {"at": {"ticks": 9}, "event": "key_press_exit"}, {"at": {"insns": 5}, "event": "key_release_all"},
        {"at": {"ticks": 2}, "event": "key_press_menu"}, {"at": {"ticks": 2}, "event": "key_press_exit"}]});
    let s = Schedule::parse(&text.to_string(), &id, &ev).unwrap();
    let names: Vec<&str> = s.entries().iter().map(|e| e.event.as_str()).collect();
    assert_eq!(names, ["key_press_menu", "key_press_exit", "key_press_exit", "key_release_all"]);
}
