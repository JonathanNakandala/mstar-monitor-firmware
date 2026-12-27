//! The `stack` group of a profile: the Dell's stacks are data, every other board has none, bad bounds are refused.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::{Board, Machine, StackConfig, StackRegion, Status, embedded, embedded_ids, registers_path};
use emu_testkit::repo_file;
use serde_json::{Value, json};

fn dell() -> Value {
    let path = repo_file("emulator-rs/data/boards/dell-up2718q.json").unwrap();
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

fn config(v: &Value) -> StackConfig {
    StackConfig::for_board(&Board::parse(&v.to_string()).unwrap())
}

fn error(v: &Value) -> String {
    Board::parse(&v.to_string()).unwrap_err().to_string()
}

fn region(name: &str, low: u32, high: u32, exclusive: bool, arm_pc: Option<u32>) -> StackRegion {
    StackRegion { name: name.to_owned(), low, high, exclusive, arm_pc }
}

/// The limits found in the firmware. Changing one in the board file needs new evidence, and this test.
#[test]
fn the_dells_limits() {
    let board = embedded("dell-up2718q").unwrap();
    assert_eq!(board.status("stack"), Some(Status::Measured));
    let c = StackConfig::for_board(&board);
    assert_eq!(c.stub_frame, 0x11c);
    assert_eq!(
        c.regions,
        [
            region("stage1", 0xb000_1000, 0xb000_1fec, false, None),
            region("prefix", 0xb000_0000, 0xb000_0ffc, false, None),
            region("main", 0x0053_2500, 0x0055_2500, true, Some(0x002d_f088)),
        ]
    );
    assert!(c.ranges.is_empty());
}

/// Nothing depends on the id: the bounds move with the file, under any name, and go away with the group.
#[test]
fn the_limits_come_from_the_file_and_not_from_the_name() {
    let mut v = dell();
    v["id"] = json!("my-board");
    assert_eq!(config(&v), config(&dell()));
    v["stack"]["regions"] = json!([{"name": "one", "low": "0x1000", "high": "0x2000", "exclusive": true}]);
    v["stack"]["interrupt_frame"] = json!(0);
    let one = StackConfig { regions: vec![region("one", 0x1000, 0x2000, true, None)], ..StackConfig::default() };
    assert_eq!(config(&v), one);
    v["id"] = json!("dell-up2718q");
    assert_eq!(config(&v), one);
    v.as_object_mut().unwrap().remove("stack");
    assert_eq!(config(&v), StackConfig::default());
    v["stack"] = Value::Null;
    assert_eq!(config(&v), StackConfig::default());
}

/// Limits belong to one program: no built-in board but the Dell has any, also not the ones that extend it. The Dell's
/// update file is the exception: it holds the same program.
#[test]
fn a_board_that_extends_another_does_not_get_its_limits() {
    for id in embedded_ids() {
        let limits = StackConfig::for_board(&embedded(id).unwrap());
        let same = matches!(id, "dell-up2718q" | "dell-up2718q-update");
        assert_eq!(limits, if same { config(&dell()) } else { StackConfig::default() }, "{id}");
    }
    let mut child = json!({"schema": "emu.board/1", "extends": "dell-up2718q", "id": "my-board", "name": "t",
        "family": "t", "soc": "MST9U4", "monitor": "t"});
    assert_eq!(config(&child), StackConfig::default());
    child["same_program"] = json!(false);
    assert_eq!(config(&child), StackConfig::default());
    child["same_program"] = json!(true);
    assert_eq!(config(&child), config(&dell()));
    child["stack"] = json!({"status": "proposed", "interrupt_frame": 0,
        "regions": [{"name": "own", "low": 4096, "high": 8192, "exclusive": false}]});
    assert_eq!(config(&child).regions, [region("own", 0x1000, 0x2000, false, None)]);
}

#[test]
fn a_build_can_bring_its_own_limits() {
    let mut v = dell();
    v["builds"] = json!([
        {"id": "a", "checks": [{"at": "0x40", "hex": "aa"}], "stack": {"interrupt_frame": "0x20"}},
        {"id": "b", "checks": [{"at": "0x40", "hex": "bb"}], "stack": null}
    ]);
    let board = Board::parse(&v.to_string()).unwrap();
    let mut image = vec![0u8; 0x100];
    let mut frame = |byte: u8| {
        image[0x40] = byte;
        board.for_image(&image).unwrap().stack.map(|s| s.stub_frame)
    };
    assert_eq!((frame(0xaa), frame(0xbb), frame(0)), (Some(0x20), None, Some(0x11c)));
}

#[test]
fn bad_limits_are_refused_with_the_place() {
    let main = "$.stack.regions[2]";
    let cases = [
        ("low", json!("0x552500"), format!("{main}: low (0x552500) must be below high (0x552500)")),
        ("low", json!("0x552504"), format!("{main}: low (0x552504) must be below")),
        ("low", json!("0x532502"), format!("{main}: 0x532502..0x552500 must be multiples of 4")),
        ("high", json!("0x10000004"), format!("{main}: 0x532500..0x10000004 must be")),
        ("high", json!("zz"), format!("{main}.high: expected a 32-bit number")),
        ("low", Value::Null, format!("{main}.low: expected a 32-bit number")),
        ("arm_pc", json!("0xa0000000"), format!("{main}.arm_pc: inside the RAM")),
        ("exclusive", json!("yes"), format!("{main}.exclusive: true or false")),
        ("name", json!("prefix"), format!("{main}: same name as, or overlaps, \"prefix\"")),
        ("name", json!(""), format!("{main}.name: empty")),
        ("top", json!(1), format!("{main}: unknown key \"top\"")),
    ];
    for (key, value, want) in cases {
        let mut v = dell();
        v["stack"]["regions"][2][key] = value;
        assert!(error(&v).contains(&want), "{key}: {}", error(&v));
    }
    let mut v = dell();
    v["stack"]["regions"][1]["high"] = json!("0xb0001004");
    assert!(error(&v).contains("overlaps, \"stage1\""), "{}", error(&v));
    for (key, value, want) in [
        ("interrupt_frame", json!("0x11e"), "$.stack.interrupt_frame: a multiple of 4"),
        ("interrupt_frame", json!("0x2000"), "$.stack.interrupt_frame: a multiple of 4"),
        ("regions", json!([]), "$.stack.regions: at least one"),
        ("status", json!("sure"), "$.stack.status"),
        ("region", json!([]), "$.stack: unknown key \"region\""),
    ] {
        let mut v = dell();
        v["stack"][key] = value;
        assert!(error(&v).contains(want), "{key}: {}", error(&v));
    }
    for key in ["low", "high", "name", "exclusive"] {
        let mut v = dell();
        v["stack"]["regions"][2].as_object_mut().unwrap().remove(key);
        assert!(error(&v).contains(&format!("missing {key:?}")), "{key}");
    }
}

/// A folder of one's own: the file's limits reach the monitor, and leaving the stack is found.
#[test]
fn a_users_folder_drives_the_monitor() {
    if registers_path().is_none() {
        return;
    }
    let dir = std::env::temp_dir().join(format!("emu-board-stack-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let mut v = dell();
    v["id"] = json!("my-board");
    v["registers"] = json!({"status": "measured", "table": "emulator-rs/data/boards/dell-up2718q/registers.json"});
    v["stack"] = json!({"status": "proposed", "interrupt_frame": 0,
        "regions": [{"name": "mine", "low": "0x540000", "high": "0x541000", "exclusive": true}]});
    std::fs::write(dir.join("emulator.json"), v.to_string()).unwrap();
    let board = Board::load_dir(&dir).unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
    let mut m = Machine::from_board(&vec![0u8; 0x0100_0000], board).unwrap();
    m.map.control().set_xip(false);
    m.cpu.r[1] = 0x0054_0004;
    // bn.addi r1,r1,-8; bt.jr r9
    m.write_memory(0x100, &[0x1c, 0x21, 0xf8, 0x85, 0x29]).unwrap();
    let config = StackConfig::for_board(m.board());
    m.start_stack_monitor(config);
    m.call(0x100, &[], &[], 100).unwrap();
    let report = m.stop_stack_monitor().unwrap();
    assert_eq!(report.contexts[0].name, "mine");
    assert!(report.violations() > 0, "{}", report.text());
}
