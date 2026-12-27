//! A name two table rows share is keyed `name@0xADDR`; evidence lookup honours both forms.

use std::fs;

use serde_json::{Value, json};

use super::dell;
use crate::Function;
use crate::classify::Class;
use crate::grade::Flag;
use crate::input::{image_functions, listing_function};
use crate::{Evidence, Run, score};

fn spans() -> Vec<(u32, u32, String)> {
    ["dup", "solo", "dup"]
        .iter()
        .enumerate()
        .map(|(i, n)| (0x1000 + 8 * i as u32, 0x1008 + 8 * i as u32, (*n).to_owned()))
        .collect()
}

fn evidence(tag: &str, functions: &Value) -> Evidence {
    let dir = std::env::temp_dir().join(format!("aeon-score-{}-{tag}", std::process::id()));
    fs::create_dir_all(&dir).expect("dir");
    let doc = json!({"schema": "aeon.confidence_evidence/1", "functions": functions});
    fs::write(dir.join("e.json"), doc.to_string()).expect("write");
    Evidence::read(&dir.join("e.json")).expect("parse")
}

fn classes(funcs: &[Function], ev: &Evidence) -> Vec<Class> {
    let ctx = dell();
    score(&Run { ctx: &ctx, ev, flag: Flag::Off }, funcs).0.iter().map(|s| s.class).collect()
}

fn keys() -> Vec<String> {
    image_functions(&[0u8; 0x20], 0x1000, 0, &spans()).expect("image").into_iter().map(|f| f.name).collect()
}

/// Pure functions at the addresses of `spans`, named by the keys the image reader produced.
fn built() -> Vec<Function> {
    keys().iter().zip(spans()).map(|(k, (a, _, _))| listing_function("bn.addi r3,r3,0x1\nbt.jr r9", a, k)).collect()
}

#[test]
fn shared_names_get_address_keys_and_unique_names_keep_theirs() {
    assert_eq!(keys(), ["dup@0x1000", "solo", "dup@0x1010"]);
}

#[test]
fn every_function_has_its_own_record() {
    let funcs = built();
    let (scored, doc) = score(&Run { ctx: &dell(), ev: &Evidence::default(), flag: Flag::Off }, &funcs);
    assert_eq!((scored.len(), doc["functions"].as_object().map(serde_json::Map::len)), (3, Some(3)));
    assert_eq!(doc["summary"]["functions"], 3);
}

#[test]
fn evidence_keyed_by_address_reaches_only_its_function_and_a_plain_name_reaches_neither() {
    let funcs = built();
    let pure = classes(&funcs, &Evidence::default());
    assert_eq!(pure, [Class::Pure; 3]);
    // Mutation: moving the declared class from one duplicate to the other moves the result with it.
    let first = evidence("dup1", &json!({"dup@0x1000": {"class": "mmio"}}));
    assert_eq!(classes(&funcs, &first), [Class::Mmio, Class::Pure, Class::Pure]);
    let second = evidence("dup2", &json!({"dup@0x1010": {"class": "mmio"}}));
    assert_eq!(classes(&funcs, &second), [Class::Pure, Class::Pure, Class::Mmio]);
    let plain = evidence("dupplain", &json!({"dup": {"class": "mmio"}}));
    assert_eq!(classes(&funcs, &plain), pure, "an ambiguous plain name is ignored");
}

#[test]
fn a_unique_name_matches_in_either_form() {
    let funcs = built();
    let plain = evidence("solo1", &json!({"solo": {"class": "mmio"}}));
    let at = evidence("solo2", &json!({"solo@0x1008": {"class": "mmio"}}));
    assert_eq!(classes(&funcs, &plain)[1], Class::Mmio);
    assert_eq!(classes(&funcs, &at)[1], Class::Mmio);
}
