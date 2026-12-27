//! The state record as JSON: the field names and shapes of the reference emulator's `state_*.jsonl` records,
//! with the full latch (`latch`, never `latch_delta`).

use emu_core::StateFields;
use emu_machine::Machine;
use serde_json::{Value, json};
use std::fmt::Write;

/// Lower-case hex.
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::with_capacity(bytes.len() * 2), |mut s, b| {
        let _ = write!(s, "{b:02x}");
        s
    })
}

/// The record of the machine's current state. `dram` false leaves `dram_sha256` null (as the reference emulator does at most records).
pub fn of_machine(m: &Machine, tag: &str, dram: bool) -> Value {
    let fields = m.state_fields_with(dram, true);
    json!({
        "tag": tag,
        "dram_sha256": dram.then(|| hex(&fields.dram_sha256)),
        "sram_sha256": hex(&fields.sram_sha256),
        "r": fields.r,
        "f": fields.f,
        "pc": fields.pc,
        "icount": fields.icount,
        "sprs": fields.sprs,
        "interrupts": fields.interrupts,
        "skipped_delays": fields.skipped_delays,
        "executed_len": fields.executed_len,
        "latch": latch(&fields),
        "next_event": m.cpu.next_event,
        "xip": m.xip(),
        "phase": m.phase().name(),
    })
}

fn latch(f: &StateFields) -> Vec<(u64, u8)> {
    f.latch.clone()
}
