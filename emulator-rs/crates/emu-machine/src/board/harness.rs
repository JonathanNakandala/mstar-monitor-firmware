//! The optional `harness` group of a profile: where a bare program is loaded and the two harness ports. NOT hardware.

use super::Status;
use super::json::{Obj, Res, obj, only, req_num};
use std::collections::BTreeMap;

/// Where the profile's DRAM view ends (the machine maps 256 MiB at 0).
const RAM_END: u64 = 0x1000_0000;
/// The register space the ports must lie in.
const MMIO: (u64, u64) = (0xa000_0000, 0xa100_0000);

/// The harness group of a synthetic board (`bare-aeon`): where a freestanding program is loaded and its two ports. The
/// ports are NOT hardware: no monitor board has them. See `emulator-rs/docs/bare_runner.md`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Harness {
    /// Default load (and entry) address of a raw image.
    pub load: u32,
    /// Initial stack pointer (r1).
    pub sp: u32,
    /// Initial link register (r9): reaching it ends the run cleanly; nothing executes there.
    pub park: u32,
    /// Register-space address of the console port: a store appends the low byte of the value.
    pub console_port: u32,
    /// Register-space address of the exit port: a store ends the run, the value is the exit code.
    pub exit_port: u32,
}

pub(super) fn harness_of(top: &Obj, statuses: &mut BTreeMap<String, Status>) -> Res<Option<Harness>> {
    let Some(v) = top.get("harness").filter(|v| !v.is_null()) else {
        return Ok(None);
    };
    let o = obj(v, "$.harness")?;
    only(o, "$.harness", &["status", "load", "sp", "park", "console_port", "exit_port"])?;
    statuses.insert("harness".to_owned(), super::json::status(o, "$.harness")?);
    let n = |key: &str| req_num(o, key, "$.harness");
    let h = Harness {
        load: n("load")?,
        sp: n("sp")?,
        park: n("park")?,
        console_port: n("console_port")?,
        exit_port: n("exit_port")?,
    };
    check(&h)?;
    Ok(Some(h))
}

fn check(h: &Harness) -> Res<()> {
    let ram = |a: u32, key: &str| {
        if u64::from(a) < RAM_END { Ok(()) } else { Err(format!("$.harness.{key}: inside the 256 MiB of RAM")) }
    };
    ram(h.load, "load")?;
    ram(h.park, "park")?;
    if u64::from(h.sp) > RAM_END || !h.sp.is_multiple_of(4) {
        return Err("$.harness.sp: 4-aligned, inside the RAM (or its end)".into());
    }
    for (a, key) in [(h.console_port, "console_port"), (h.exit_port, "exit_port")] {
        if !(MMIO.0..MMIO.1 - 4).contains(&u64::from(a)) || !a.is_multiple_of(4) {
            return Err(format!("$.harness.{key}: 4-aligned, inside the register space"));
        }
    }
    if h.console_port == h.exit_port {
        return Err("$.harness: console_port and exit_port must differ".into());
    }
    Ok(())
}

impl Harness {
    /// The profile value as JSON-free text for messages.
    #[must_use]
    pub fn describe(&self) -> String {
        format!(
            "load {:#x} sp {:#x} park {:#x} console {:#x} exit {:#x}",
            self.load, self.sp, self.park, self.console_port, self.exit_port
        )
    }
}
