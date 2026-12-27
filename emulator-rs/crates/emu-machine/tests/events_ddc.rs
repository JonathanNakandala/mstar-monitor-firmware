//! The `ddc` effect of the `events` group, profile side. Default tier, no firmware: the profile data of the LG
//! 28MQ780, the parse errors (each names the path of the field) and the `payload` key of a schedule entry. The delivery on a
//! made-up board is `events_ddc_delivery.rs`, the runs on the real image `events_ddc_lg.rs` (ignored tier). Emulator only.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::Schedule;
use emu_machine::{Board, Effect, embedded, embedded_ids};
use emu_testkit::repo_file;
use serde_json::{Value, json};

const BRIDGE: u32 = 0x30_0A00;
const POINTER: u32 = 0xA000_7DA4;
const STATUS: u32 = 0xA000_7CA8;
const IRQ_STATUS: u32 = 0xA020_32F8;
const FIFO: u32 = 0x4880;

fn dell() -> Value {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn effect() -> Value {
    json!({"kind": "ddc", "payload": ["0x01", "0x10"], "xdata_read": BRIDGE, "fifo_base": FIFO, "fifo_size": 128,
        "pointer": {"address": POINTER, "value": 0, "width": 2},
        "registers": [{"address": STATUS, "value": "0x88", "width": 1}],
        "irq": {"spr_bit": 3, "status": {"address": IRQ_STATUS, "value": "0x4000", "width": 4}},
        "reads": "test only: made-up board"})
}

fn with(effect: &Value) -> Value {
    let mut v = dell();
    v["events"] = json!({"status": "proposed", "events": {"rx": {"what": "x", "effects": [effect]}}});
    v
}

fn parse_err(v: &Value) -> String {
    Board::parse(&v.to_string()).unwrap_err().to_string()
}

fn changed(key: &str, value: Value) -> Value {
    let mut e = effect();
    if value.is_null() {
        e.as_object_mut().unwrap().remove(key)
    } else {
        e.as_object_mut().unwrap().insert(key.into(), value)
    };
    e
}

#[test]
fn the_lg_profile_defines_read_only_ddc_events_with_citations() {
    let b = embedded("lg-28mq780").unwrap();
    let names: Vec<&str> = b.events.names().into_iter().filter(|n| n.starts_with("ddc_")).collect();
    assert_eq!(names, ["ddc_capabilities_0", "ddc_get_vcp_03", "ddc_get_vcp_10", "ddc_timing_report"]);
    for name in names {
        let [c] = b.events.events[name].effects.as_slice() else { panic!("{name}: one effect") };
        let Effect::Ddc(rx) = &c.effect else { panic!("{name}: a ddc effect") };
        assert!(matches!(rx.payload[0], 0x01 | 0x07 | 0xF3), "{name}: a read-only opcode, never a vendor CC command");
        assert_eq!(
            (rx.xdata_read, rx.fifo_base, rx.pointer.address, rx.spr_bit),
            (0x20_C71F, 0x4880, POINTER, 3),
            "{name}"
        );
        assert_eq!((rx.irq_status.address, rx.irq_status.value), (IRQ_STATUS, 0x4000), "{name}");
        for needle in ["0x31d1e7", "0x2499cb", "0x20b131", "0x20c71f", "0x7ca8", "0x7da4"] {
            assert!(c.reads.contains(needle), "{name}: the citation names {needle}");
        }
    }
}

#[test]
fn boards_whose_receive_path_is_not_established_define_no_ddc_event() {
    for id in embedded_ids() {
        // The Dell's update file holds the same program as its full copy, so it has the same events.
        if matches!(id, "lg-28mq780" | "dell-up2718q" | "dell-up2718q-update") {
            continue;
        }
        let b = embedded(id).unwrap();
        let any = b.events.events.values().flat_map(|d| &d.effects).any(|c| matches!(c.effect, Effect::Ddc(_)));
        assert!(!any, "{id}: no ddc event");
    }
}

#[test]
fn the_dell_profile_delivers_read_only_ddc_messages_as_interrupt_110() {
    let b = embedded("dell-up2718q").unwrap();
    let names: Vec<&str> = b.events.names().into_iter().filter(|n| n.starts_with("ddc_")).collect();
    assert_eq!(names, ["ddc_capabilities_0", "ddc_get_vcp_10"]);
    for name in names {
        let [c] = b.events.events[name].effects.as_slice() else { panic!("{name}: one effect") };
        let Effect::Ddc(rx) = &c.effect else { panic!("{name}: a ddc effect") };
        assert!(matches!(rx.payload[0], 0x01 | 0xF3), "{name}: a read-only opcode");
        assert_eq!((rx.xdata_read, rx.fifo_base, rx.spr_bit), (0x21_12E6, 0x4700, 3), "{name}");
        assert_eq!((rx.irq_status.address, rx.irq_status.value), (IRQ_STATUS, 0x4000), "{name}");
    }
}

#[test]
fn parse_errors_name_the_field() {
    let cases = [
        (changed("payload", json!([])), "$.events.events.rx.effects[0].payload: 1 to 127 bytes"),
        (changed("payload", json!([256])), "$.events.events.rx.effects[0].payload[0]: a byte"),
        (changed("payload", Value::Null), "$.events.events.rx.effects[0]: missing \"payload\""),
        (changed("payload", json!(vec![1; 128])), "payload: 1 to 127 bytes"),
        (changed("xdata_read", Value::Null), "missing \"xdata_read\""),
        (changed("fifo_size", json!(3)), "$.events.events.rx.effects[0].fifo_size"),
        (changed("fifo_size", json!(0x200)), "fifo_size: 1 to 256 bytes"),
        (changed("pointer", json!({"address": POINTER, "value": 0, "width": 4})), "pointer.width: 2"),
        (changed("pointer", json!({"address": POINTER, "value": 0, "width": 2, "x": 1})), "unknown key \"x\""),
        (
            changed("registers", json!([{"address": 1, "value": 0x100, "width": 1}])),
            "registers[0].value: does not fit 1 byte",
        ),
        (
            changed("irq", json!({"spr_bit": 40, "status": {"address": 1, "value": 1, "width": 4}})),
            "irq.spr_bit: 0 to 31",
        ),
        (changed("irq", json!({"spr_bit": 3})), "$.events.events.rx.effects[0].irq: missing \"status\""),
        (changed("colour", json!(1)), "unknown key \"colour\""),
        (changed("reads", json!(" ")), "cite the firmware code"),
    ];
    for (e, needle) in cases {
        let err = parse_err(&with(&e));
        assert!(err.contains(needle), "wanted {needle:?} in {err:?}");
    }
    assert!(Board::parse(&with(&effect()).to_string()).is_ok());
}

fn schedule_text(entry: &Value) -> String {
    json!({"schema": "emu.events/1", "events": [entry]}).to_string()
}

#[test]
fn a_schedule_entry_may_carry_a_payload_only_for_a_ddc_event() {
    let b = embedded("lg-28mq780").unwrap();
    let ok = Schedule::parse(
        &schedule_text(&json!({"at": {"ticks": 5}, "event": "ddc_get_vcp_10", "payload": [1, 16]})),
        &b.id,
        &b.events,
    );
    assert_eq!(ok.unwrap().entries()[0].payload, Some(vec![1, 16]));
    let plain =
        Schedule::parse(&schedule_text(&json!({"at": {"ticks": 5}, "event": "ddc_get_vcp_10"})), &b.id, &b.events);
    assert_eq!(plain.unwrap().entries()[0].payload, None);
    for (entry, needle) in [
        (json!({"at": {"ticks": 5}, "event": "ddc_get_vcp_10", "payload": [256]}), "$.events[0].payload[0]: a byte"),
        (json!({"at": {"ticks": 5}, "event": "ddc_get_vcp_10", "payload": []}), "$.events[0].payload: 1 to 127 bytes"),
        (json!({"at": {"ticks": 5}, "event": "ddc_get_vcp_10", "payload": "01"}), "expected an array of bytes"),
        (json!({"at": {"ticks": 5}, "event": "ddc_get_vcp_10", "bytes": [1]}), "unknown key \"bytes\""),
    ] {
        let err = Schedule::parse(&schedule_text(&entry), &b.id, &b.events).unwrap_err().to_string();
        assert!(err.contains(needle), "wanted {needle:?} in {err:?}");
    }
    let d = embedded("dell-up2718q").unwrap();
    let none = json!({"at": {"ticks": 5}, "event": "key_press_menu", "payload": [1, 16]});
    let err = Schedule::parse(&schedule_text(&none), &d.id, &d.events).unwrap_err().to_string();
    assert!(err.contains("has no ddc effect to take a payload"), "{err}");
}
