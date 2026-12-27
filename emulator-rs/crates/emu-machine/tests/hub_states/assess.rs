//! The reading of one class row: boot stage, hub-control lines, and what the USB-HID bridge needs. Grades follow:
//! `I` emulator-derived (a model run, not hardware), `C` proven by code, `U` unknown. Nothing here is a hardware claim.
#![allow(dead_code, unreachable_pub, clippy::unwrap_used, clippy::indexing_slicing)]

use serde_json::{Value, json};

/// Whether the PM program (bank 0 intact) took bit 5 of the output enable as an output in the model run.
fn pm_drives_bit5(pm: &Value) -> bool {
    pm["boot"]["enable_0x42e"].as_u64().is_some_and(|e| e & 0x20 == 0)
}

/// Verdict for the USB-HID bridge (the hub enumerates and the ISP bridge is reachable) in this class.
pub fn assess(group: &str, ap: &Value, pm: &Value) -> Value {
    let verdict = ap["verdict"].as_str().unwrap_or("");
    let pm_bit5 = pm_drives_bit5(pm);
    let pm_ran = pm["boot"]["sub_state_5536"] == 3;
    let (bridge, grade, why) = if verdict == "main-loop" && ap["driven_by_ap"] == true {
        (
            "expected-normal-route",
            "I",
            "the application reaches its main loop and drives the hub lines as on a working unit (latch 0x35 after settling, no host-detect level served)",
        )
    } else if verdict == "crc-loop" {
        (
            "unknown-board-dependent",
            "U",
            "the application never runs, so nothing in the application drives the hub lines [C]; the PM program, if released, leaves hub lines to the latch reset value and board pulls",
        )
    } else {
        (
            "unknown-model-limit",
            "U",
            "the emulator stopped on an instruction it does not model; the real chip's behaviour on these bytes is not shown",
        )
    };
    json!({
        "boot_stage_reached": format!("{}{}", ap["phase"].as_str().unwrap_or(""), if verdict == "main-loop" { " (main loop)" } else { "" }),
        "boot_stage_grade": if verdict == "crc-loop" { "C" } else { "I" },
        "ap_drives_hub_lines": {"value": ap["driven_by_ap"], "grade": "I"},
        "pm_program_ran_to_running_state": {"value": pm_ran, "grade": "I", "note": "standalone PM model; who releases the PM when the AP never boots is unknown (USB-06)"},
        "pm_takes_bit5_of_0x42e_as_output": {"value": pm_bit5, "grade": "I", "note": "bit 5 is the hub-power candidate [I]; the level driven is the latch 0x42c reset value, unknown [U]"},
        "bridge_available": {"verdict": bridge, "grade": grade, "why": why, "damage_group": group},
    })
}

/// The table-level facts: the schema, the grades and exactly what the emulator does not model.
pub fn meta() -> Value {
    json!({
        "schema": "boot_failure_hub_states/1",
        "task": "boot-failure-classes",
        "grades": {"C": "proven by code or by a deterministic offline run of the code itself", "I": "emulator-derived or inferred, not hardware", "U": "unknown"},
        "registers": {
            "latch": {"tp": "0x42c", "ap_address": "0xa0000858"}, "enable": {"tp": "0x42e", "ap_address": "0xa000085c", "meaning": "0 = pin driven"},
            "detect": {"tp": "0x424", "ap_address": "0xa0000848"},
        },
        "not_modelled": [
            "USB5734 hub, upstream switch, host and enumeration: there is no device; hub state is the documented meaning of the pins [I]",
            "board pull resistors and straps and the hardware reset value of latch 0x42c (the model reads 0 before the first write)",
            "who releases the PM 8051 and the AEON at power-on (USB-06): the PM model runs standalone from its reset vector",
            "the watchdog: the stage-2 CRC loop never resets in the model (USB-17)",
            "PM and AP run in separate models; the Dell machine has no PM peer attached, so PM and AP pin writes are logged separately",
            "host-detect level: the model serves 0 on 0x424 bits 0 and 1 (no upstream host)",
        ],
        "method": "AP: store watches on 0x42c/0x42e (Log) and the register log for 0x424 reads, boot to the main loop (or the stop), then 2000 ticks; PM: stub run plus PM program for 3,000,000 instructions with 0x42e preset to 0xFF, the write log and a single-stepped list of every change to 0x42c/0x42e",
    })
}
