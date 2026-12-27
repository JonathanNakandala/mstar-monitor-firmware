//! The `interrupt.delivery` profile field. Absent means the nested call (the behaviour of every shipped profile);
//! `"vector"` is the opt-in executor delivery; anything else is refused with the path. No firmware needed.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{Board, Delivery, embedded, embedded_ids};
use emu_testkit::repo_file;

fn dell_text() -> String {
    std::fs::read_to_string(repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap()).unwrap()
}

fn with_delivery(value: serde_json::Value) -> String {
    let mut v: serde_json::Value = serde_json::from_str(&dell_text()).unwrap();
    v["interrupt"]["delivery"] = value;
    v.to_string()
}

#[test]
fn no_shipped_profile_names_a_delivery_and_all_are_nested() {
    for id in embedded_ids() {
        assert_eq!(embedded(id).unwrap().interrupt.delivery, Delivery::Nested, "{id}");
        let path = repo_file(&format!("emulator-rs/data/boards/{id}.json")).unwrap();
        assert!(!std::fs::read_to_string(path).unwrap().contains("\"delivery\""), "{id}: opt-in only");
    }
}

#[test]
fn the_field_accepts_nested_vector_and_null_and_refuses_the_rest() {
    let get = |v| Board::parse(&with_delivery(v)).map(|b| b.interrupt.delivery);
    assert_eq!(get(serde_json::json!("vector")).unwrap(), Delivery::Vector);
    assert_eq!(get(serde_json::json!("nested")).unwrap(), Delivery::Nested);
    assert_eq!(get(serde_json::Value::Null).unwrap(), Delivery::Nested);
    for bad in [serde_json::json!("Vector"), serde_json::json!(1), serde_json::json!(true), serde_json::json!("")] {
        let e = get(bad).unwrap_err().to_string();
        assert!(e.contains("$.interrupt.delivery"), "{e}");
    }
}

#[test]
fn the_nested_default_leaves_the_profile_text_used_by_the_cache_key_unchanged() {
    // The boot cache hashes `{board:?}`: the nested default prints no `delivery` field, `vector` prints it.
    let nested = Board::parse(&dell_text()).unwrap();
    assert!(!format!("{nested:?}").contains("delivery"));
    let vector = Board::parse(&with_delivery(serde_json::json!("vector"))).unwrap();
    assert!(format!("{vector:?}").contains("delivery: Vector"));
    assert_ne!(format!("{nested:?}"), format!("{vector:?}"), "a vector profile is a different cache key");
}

#[test]
fn the_delivery_names_round_trip_and_nested_is_the_default() {
    assert_eq!((Delivery::Nested.name(), Delivery::Vector.name()), ("nested", "vector"));
    assert_eq!(Delivery::default(), Delivery::Nested);
}
