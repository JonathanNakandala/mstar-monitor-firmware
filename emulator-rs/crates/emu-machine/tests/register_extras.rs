//! Every register sidecar named after a board is merged by that board's profile, or is listed here as loaded on request.
//! A sidecar left out of `extra` makes its registers unknown in every run (the Dell factory menu's Reset BID).

use emu_bus::Kind;
use emu_machine::embedded;
use serde_json::Value;
use std::path::PathBuf;

/// Sidecars a tool or test names itself.
const ON_REQUEST: [&str; 4] = [
    "cooler-master-gp27u.real_keys.registers.json",
    "ktc-m27p20p.real_keys.registers.json",
    "lg-28mq780.focus.registers.json",
    "lg-28mq780.menu_open.registers.json",
];

#[test]
fn every_board_sidecar_is_in_its_profile() {
    let boards = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../data/boards");
    let mut seen = 0;
    for entry in std::fs::read_dir(boards.join("registers")).unwrap() {
        let file = entry.unwrap().file_name().into_string().unwrap();
        let Some((board, _)) = file.split_once('.') else { continue };
        if !file.ends_with(".registers.json") || ON_REQUEST.contains(&file.as_str()) {
            continue;
        }
        let profile = std::fs::read_to_string(boards.join(format!("{board}.json"))).unwrap();
        let profile: Value = serde_json::from_str(&profile).unwrap();
        let named = format!("registers/{file}");
        let registers = &profile["registers"];
        let listed = registers["extra"].as_array().into_iter().flatten().any(|v| v == named.as_str());
        let is_table = registers["table"].as_str().is_some_and(|t| t.ends_with(&named));
        assert!(listed || is_table, "{named} is not in data/boards/{board}.json");
        seen += 1;
    }
    assert!(seen > 10, "only {seen} sidecars found");
}

/// Added code can ask the stock drawing function for a gradient; a strict run must not stop at the slope registers.
#[test]
fn the_dell_takes_the_slopes_of_a_gradient() {
    let table = embedded("dell-up2718q").unwrap().load_table().unwrap();
    for n in 0x72..0x80 {
        assert!(table.allows(0xa020_5000 + 4 * n, Kind::Write, 0), "register {n:#x} of the 2D engine");
    }
}
