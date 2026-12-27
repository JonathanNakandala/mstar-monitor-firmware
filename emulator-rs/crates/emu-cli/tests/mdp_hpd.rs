//! what the Dell application does to its own hot-plug outputs of the two `DisplayPort` receivers. The monitor's HPD is an
//! output, so no source model reads it; the writes are recorded here (DP, receiver 0: RIU byte `0xa0002359`; mDP, receiver
//! 1: `0xa0002559`, bit 4 of each). That the bit drives the connector's HPD pin is inferred.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use emu_testkit::{repo_file, skip_unless};
use serde_json::{Value, json};
use std::io::Write;
use std::process::{Command, Stdio};

#[test]
#[ignore = "needs the flash dump; boots the stock application, about 20 s"]
fn an_input_switch_toggles_the_hot_plug_bit_of_both_displayport_receivers() {
    let dump = skip_unless!(repo_file("firmware-library/UP2718Q-full-1.bin"));
    let scratch = common::scratch("mdp_hpd");
    let effects = json!({"ranges": [[3_927_828, 3_928_212]], "reads_after": [0, 0], "devices": false, "tick_delta": 0});
    let source = json!({"schema": "emu.source/1", "board": "dell-up2718q", "devices": {"d": {"kind": "pc", "link": "dp"}},
        "ports": {"dp0": "d", "dp1": "d"}, "signals": {"s": {"timing": "cta:97"}},
        "timeline": [{"at": {"ticks": 0}, "do": "plug", "port": "dp0", "signal": "s"},
                     {"at": {"ticks": 0}, "do": "plug", "port": "dp1", "signal": "s"}]});
    let requests = [
        json!({"op": "load", "image": dump.to_str().unwrap(), "board": "dell-up2718q", "effects": effects}),
        json!({"op": "source", "file": source}),
        json!({"op": "run", "ticks": 30_000}),
        json!({"op": "effects"}),
        json!({"op": "ddc", "payload": "03600010", "allow_writes": true}),
        json!({"op": "run", "ticks": 30_000}),
        json!({"op": "effects"}),
    ];
    let input = requests.map(|r| r.to_string()).join("\n") + "\n";
    let mut child = Command::new(env!("CARGO_BIN_EXE_emu"))
        .args(["serve", "--scratch", scratch.to_str().unwrap()])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(input.as_bytes()).unwrap();
    let out = child.wait_with_output().unwrap();
    let lines: Vec<Value> = common::stdout(&out).lines().map(|l| serde_json::from_str(l).unwrap()).collect();
    assert_eq!(lines.len(), 7, "{}", common::stderr_of(&out));
    assert!(lines.iter().all(|l| l["ok"] == json!(true)), "{lines:?}");
    for register in ["0xa0002359", "0xa0002559"] {
        assert!(lines[3]["result"]["mmio"].get(register).is_none(), "{register} written before the switch");
        assert_eq!(lines[6]["result"]["mmio"][register]["values"], json!([0, 16]), "{register}");
    }
}
