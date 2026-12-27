//! OSD Timer and Transparency rows. Rust only: the Python scenario port has no such row.
//!
//! Unlike the HDMI rows these need no register served by the scenario layer: the OSD step functions are stock firmware
//! that run on the booted machine. A row is therefore data (what to set before the call and what the firmware must then
//! show), parsed at load time from the spec, the only source of the row values. The machine side
//! (`emu-machine/tests/osd_rows.rs`) sets the bytes, calls the stock functions with `Machine::call` and compares.
//! Every row is `proposed`: the values come from runs of the stock code, none is measured on a unit.
//! Evidence tags: [C] code or run, [I] inferred, [U] unknown.

use emu_core::{EmuError, EmuResult};
use serde_json::Value;

/// The checked-in spec (research result, data only).
const EMBEDDED: &str = include_str!("../../../../data/input-model/osd_timer.json");

/// Run-time address of a listing label: the application is linked 0x3800 above the listing.
#[must_use]
pub const fn run_addr(label: u32) -> u32 {
    label + 0x3800
}

/// Listing labels of the stock functions [C].
pub mod label {
    /// `transparency_step(dir)`: up is 1, down is 0; returns 1 if the level changed.
    pub const TRANSPARENCY_STEP: u32 = 0x26_8BC0;
    /// `timer_step(dir)`.
    pub const TIMER_STEP: u32 = 0x26_3C95;
    /// `osd_timer_reload()`: seconds by UI state.
    pub const RELOAD: u32 = 0x25_65FA;
    /// `osd_timer_countdown()`.
    pub const COUNTDOWN: u32 = 0x26_0B8B;
    /// The settings sanitiser.
    pub const SANITISE: u32 = 0x26_141B;
}

/// Pointer to the settings block `S` (a RAM word) [C].
pub const SETTINGS_PTR: u32 = 0x3B_FD70;
/// `S` offset of the Transparency level (0..5) [C].
pub const TRANSPARENCY_AT: u32 = 0xC76;
/// `S` offset of the Timer seconds [C].
pub const TIMER_AT: u32 = 0xC7B;
/// OSD UI state byte [C].
pub const UI_STATE: u32 = 0x46_E088;
/// Remaining seconds, a word [C].
pub const SECONDS: u32 = 0x46_BB34;
/// Once-a-second tick flag the timer ISR sets [C].
pub const TICK_FLAG: u32 = 0x46_BB31;
/// Event word; bit 0 is set when the countdown reaches 0 from 1 [C].
pub const EVENT: u32 = 0x46_A45C;
/// GOP alpha byte: read-modify-write, bits 7:2 are the alpha, bits 1:0 are kept [C run, I meaning].
pub const ALPHA_REG: u32 = 0xA024_0628;
/// GOP bank select (16 bit), read and written back unchanged [C run].
pub const BANK_REG: u32 = 0xA024_0600;
/// GOP latch (16 bit), written 0x100 then 0 around the alpha write [C run].
pub const LATCH_REG: u32 = 0xA024_05FC;

/// The alpha argument of the GOP call for a Transparency level: `0x3f - 8 * level` (63 opaque) [C run].
#[must_use]
pub const fn alpha_argument(level: u8) -> u8 {
    0x3F - 8 * level
}

/// The byte the firmware leaves in [`ALPHA_REG`]: the alpha in bits 7:2, the old bits 1:0 kept [C run].
#[must_use]
pub const fn alpha_byte(argument: u8, old: u8) -> u8 {
    (argument << 2) | (old & 3)
}

/// One thing a row sets before the stock code runs.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Set {
    /// A byte of the settings block (`S + offset`).
    Setting {
        /// Offset into `S`.
        offset: u32,
        /// The byte.
        value: u8,
    },
    /// A RAM byte.
    Ram {
        /// Run-time address.
        addr: u32,
        /// The byte.
        value: u8,
    },
}

/// What a row checks.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    /// `transparency_level_N`.
    Transparency,
    /// `timer_Ns`: step neighbours and the reload in the user-timer states.
    Timer,
    /// `timer_expiry_user_state`: reload, then ticks to the event.
    Expiry,
    /// `timer_zero_by_ddc`: reload 0 and a countdown that never fires.
    ZeroByDdc,
    /// `timer_save_roundtrip`: the saved EEPROM bytes after a step and a confirm.
    SaveRoundtrip,
    /// `factory_mode_not_saved`: documented only.
    FactoryNotSaved,
}

/// A step result: whether the level changed and the level after.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Step {
    /// The function returned 1.
    pub changed: bool,
    /// Level after the step.
    pub level: u8,
}

/// The numbers a row must reproduce.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Expect {
    /// Transparency: GOP alpha argument and the two step results.
    Transparency {
        /// `0x3f - 8 * level`.
        alpha: u8,
        /// Step up.
        up: Step,
        /// Step down.
        down: Step,
    },
    /// Timer: the value after a step up and down (the end stops stay put) and the reload in the user states.
    Timer {
        /// After step up.
        up: u8,
        /// After step down.
        down: u8,
        /// Seconds loaded in a user-timer state.
        reload: u8,
    },
    /// Prose only (the spec gives no numbers to compare); the row's numbers are in the machine test.
    Note(String),
}

/// One row of the spec.
#[derive(Clone, Debug)]
pub struct Row {
    /// Row id.
    pub id: String,
    /// What it checks.
    pub kind: Kind,
    /// What is set first, in order.
    pub sets: Vec<Set>,
    /// What must come out.
    pub expect: Expect,
}

fn bad(why: &str) -> EmuError {
    EmuError::InvalidImage(format!("osd timer transparency spec: {why}"))
}

fn num(text: &str) -> Option<u32> {
    let t = text.trim();
    t.strip_prefix("0x").map_or_else(|| t.parse().ok(), |h| u32::from_str_radix(h, 16).ok())
}

fn byte(v: &Value) -> Option<u8> {
    u8::try_from(v.as_u64()?).ok()
}

fn step(v: &Value) -> Option<Step> {
    Some(Step { changed: v.get("changed")?.as_bool()?, level: byte(v.get("new_level")?)? })
}

fn set_of(s: &Value) -> Option<Set> {
    let (reg, value) = (s.get("reg")?.as_str()?, u8::try_from(num(s.get("value")?.as_str()?)?).ok()?);
    if let Some(offset) = reg.strip_prefix("S+") {
        Some(Set::Setting { offset: num(offset)?, value })
    } else {
        Some(Set::Ram { addr: num(reg.strip_prefix("ram.")?)?, value })
    }
}

fn kind_of(id: &str) -> Option<Kind> {
    Some(match id {
        "timer_expiry_user_state" => Kind::Expiry,
        "timer_zero_by_ddc" => Kind::ZeroByDdc,
        "timer_save_roundtrip" => Kind::SaveRoundtrip,
        "factory_mode_not_saved" => Kind::FactoryNotSaved,
        _ if id.starts_with("transparency_level_") => Kind::Transparency,
        _ if id.starts_with("timer_") && id.ends_with('s') => Kind::Timer,
        _ => return None,
    })
}

fn row(v: &Value) -> Option<Row> {
    let id = v.get("id")?.as_str()?;
    let kind = kind_of(id)?;
    let rec = v.get("expected_records")?;
    let sets: Vec<Set> =
        v.get("sets").and_then(Value::as_array).map_or_else(Vec::new, |a| a.iter().filter_map(set_of).collect());
    let expect = match kind {
        Kind::Transparency => Expect::Transparency {
            alpha: byte(rec.get("gop_alpha_argument")?)?,
            up: step(rec.get("step_up_result")?)?,
            down: step(rec.get("step_down_result")?)?,
        },
        Kind::Timer => Expect::Timer {
            up: byte(rec.get("step_up")?)?,
            down: byte(rec.get("step_down")?)?,
            reload: byte(rec.get("reload_seconds_in_user_states")?)?,
        },
        _ => Expect::Note(rec.as_str()?.to_owned()),
    };
    Some(Row { id: id.to_owned(), kind, sets, expect })
}

/// The 14 rows of the checked-in spec, in spec order.
///
/// # Errors
/// `InvalidImage` if the spec does not parse or a row is not in the expected shape (a test keeps that from happening).
pub fn rows() -> EmuResult<Vec<Row>> {
    let v: Value = serde_json::from_str(EMBEDDED).map_err(|e| bad(&e.to_string()))?;
    let list = v.get("scenarios").and_then(Value::as_array).ok_or_else(|| bad("scenarios"))?;
    list.iter().map(|s| row(s).ok_or_else(|| bad(&format!("row {s}")))).collect()
}

/// One row by id.
///
/// # Errors
/// `InvalidArgument` for an unknown id, or as [`rows`].
pub fn row_by_id(id: &str) -> EmuResult<Row> {
    rows()?.into_iter().find(|r| r.id == id).ok_or_else(|| EmuError::InvalidArgument(format!("unknown OSD row {id}")))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn the_spec_has_the_14_rows() {
        let all = rows().unwrap();
        let ids: Vec<&str> = all.iter().map(|r| r.id.as_str()).collect();
        assert_eq!(ids.len(), 14, "{ids:?}");
        assert!(ids.contains(&"factory_mode_not_saved") && ids.contains(&"timer_60s"));
        assert!(row_by_id("nope").is_err());
    }

    #[test]
    fn alpha_arguments_and_bytes_follow_the_runs() {
        assert_eq!((0..6).map(alpha_argument).collect::<Vec<_>>(), [63, 55, 47, 39, 31, 23]);
        // Read 0xdd (low bits 01): levels 2, 4, 5 gave 0xbd, 0x7d, 0x5d in the run.
        assert_eq!([2, 4, 5].map(|l| alpha_byte(alpha_argument(l), 0xDD)), [0xBD, 0x7D, 0x5D]);
    }

    #[test]
    fn transparency_rows_agree_with_the_formula_and_the_stops() {
        for r in rows().unwrap().iter().filter(|r| r.kind == Kind::Transparency) {
            let Expect::Transparency { alpha, up, down } = r.expect else { panic!("{}", r.id) };
            let Some(Set::Setting { offset: TRANSPARENCY_AT, value }) = r.sets.first().copied() else { panic!() };
            assert_eq!(alpha, alpha_argument(value), "{}", r.id);
            assert_eq!((up.changed, up.level), (value < 5, (value + 1).min(5)), "{}", r.id);
            assert_eq!((down.changed, down.level), (value > 0, value.saturating_sub(1)), "{}", r.id);
        }
    }

    #[test]
    fn timer_rows_agree_with_the_step_rule() {
        for r in rows().unwrap().iter().filter(|r| r.kind == Kind::Timer) {
            let Expect::Timer { up, down, reload } = r.expect else { panic!("{}", r.id) };
            let Some(Set::Setting { offset: TIMER_AT, value }) = r.sets.first().copied() else { panic!() };
            assert_eq!((up, down, reload), ((value + 1).min(60), value.saturating_sub(1).max(5), value), "{}", r.id);
        }
    }
}
