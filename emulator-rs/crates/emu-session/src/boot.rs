//! `load`: the image, the board profile, the boot (real or from the snapshot cache), the OSD hooks and the key driver.
//! Nothing here reads the environment: the cache directory is the one the server was started with.

use crate::capture::Capture;
use crate::loaded::Loaded;
use crate::policy::{Scratch, ensure_ignored};
use crate::powercycle::PowerCycle;
use crate::proto::{Args, Failure};
use emu_keys::{Driver, Probe};
use emu_machine::cache::{BootTarget, Cache};
use emu_machine::{
    BOOT_LIMIT, Board, Decision, Delivery, EffectsConfig, Machine, OsdStart, Settings, attach_settings, embedded,
};
use emu_osd::OsdMap;
use emu_osd::cell;
use emu_osd::cellstate::{CellState, cell_state};
use serde_json::Value;
use std::path::PathBuf;

/// The fields `load` takes.
pub(crate) const FIELDS: [&str; 14] = [
    "image",
    "board",
    "cache",
    "interrupt_delivery",
    "pm_peer",
    "osd",
    "recorder_blocks",
    "lang",
    "settings",
    "effects",
    "osd_start",
    "keep_eeprom",
    "wake_cause",
    "eeprom",
];

/// `settings`: a profile file or an inline `emu.settings/1` document.
fn settings_of(a: &Args, default: Option<&Settings>) -> Result<Option<Settings>, Failure> {
    let parsed = match a.opt_value("settings") {
        None => return Ok(default.cloned()),
        Some(Value::String(path)) => {
            let text = std::fs::read_to_string(path).map_err(|e| Failure::new("io", format!("{path}: {e}")))?;
            Settings::parse(&text)
        }
        Some(doc) => Settings::from_value(doc),
    };
    parsed.map(Some).map_err(|e| Failure::bad(e.to_string()))
}

/// The blocks the flight recorder keeps unless the request says otherwise.
const RECORDER: u32 = 4096;
/// Boot cache size bound when the server makes its own cache directory.
const CACHE_MB: u64 = 2048;

fn emu(e: impl std::fmt::Display) -> Failure {
    Failure::new("emulator", e.to_string())
}

fn board_of(choice: &str, flash: &[u8]) -> Result<Board, Failure> {
    if choice != "auto" {
        return Board::find(choice).map_err(|e| Failure::bad(e.to_string()));
    }
    match Board::detect_embedded(flash).map_err(emu)? {
        Decision::Matched(m) => embedded(&m.board).map_err(emu),
        Decision::Ambiguous(ids) => Err(Failure::bad(format!("several profiles match ({}): name one", ids.join(", ")))),
        Decision::Unknown(why) => Err(Failure::bad(format!("no profile matches the image ({why}): name a board"))),
    }
}

fn tuned(mut board: Board, a: &Args) -> Result<Board, Failure> {
    match a.opt_str("interrupt_delivery")? {
        None => {}
        Some("nested") => board.interrupt.delivery = Delivery::Nested,
        Some("vector") => board.interrupt.delivery = Delivery::Vector,
        Some(o) => return Err(Failure::bad(format!("interrupt_delivery: {o:?} is not nested or vector"))),
    }
    Ok(match a.opt_str("pm_peer")? {
        None | Some("default") => board,
        Some("off") => board.without_pm_peer(),
        Some("evidence_only") => board.pm_peer_evidence_only(),
        Some(o) => return Err(Failure::bad(format!("pm_peer: {o:?} is not default, off or evidence_only"))),
    })
}

/// The cache of a request: off, or in the server's directory (or `<scratch>/boot-cache`, a folder fit for vendor data).
fn cache_for(on: bool, dir: Option<&PathBuf>, scratch: &Scratch) -> Result<Cache, Failure> {
    if !on {
        return Ok(Cache::off());
    }
    if let Some(d) = dir {
        return Ok(Cache::at(d, CACHE_MB << 20));
    }
    ensure_ignored(scratch)?;
    Ok(Cache::at(scratch.root().join("boot-cache"), CACHE_MB << 20))
}

/// `effects`: `{"ranges": [[lo, hi], ...], "reads_after": [lo, hi], "devices": bool, "tick_delta": n}` (all optional).
fn effects_of(a: &Args) -> Result<Option<EffectsConfig>, Failure> {
    let Some(v) = a.opt_value("effects") else { return Ok(None) };
    let bad = || Failure::bad("effects: {ranges: [[lo, hi]], reads_after: [lo, hi], devices: bool, tick_delta: n}");
    let pair = |p: &Value| {
        let n = |i: usize| p.get(i).and_then(Value::as_u64).and_then(|x| u32::try_from(x).ok());
        Some((n(0)?, n(1)?))
    };
    let mut c = EffectsConfig::default();
    for (key, value) in v.as_object().ok_or_else(bad)? {
        match key.as_str() {
            "ranges" => {
                let list = value.as_array().ok_or_else(bad)?;
                c.ranges = list.iter().map(pair).collect::<Option<_>>().ok_or_else(bad)?;
            }
            "reads_after" => c.reads_after = Some(pair(value).ok_or_else(bad)?),
            "devices" => c.devices = value.as_bool().ok_or_else(bad)?,
            "tick_delta" => c.tick_delta = value.as_i64().and_then(|n| i32::try_from(n).ok()).ok_or_else(bad)?,
            _ => return Err(bad()),
        }
    }
    Ok(Some(c))
}

fn boot(
    flash: &[u8],
    board: Board,
    cache: &Cache,
    settings: Option<&Settings>,
    effects: Option<&EffectsConfig>,
    cycle: &PowerCycle,
) -> Result<Machine, Failure> {
    // A boot with saved settings is always real: the cache holds boots without an EEPROM. So is a recorded one.
    if settings.is_none()
        && effects.is_none()
        && !cycle.active()
        && cache.dir().is_some()
        && let Ok(b) = cache.boot(flash, &board, &BootTarget::MAIN_LOOP)
    {
        return Ok(b.machine);
    }
    let mut m = Machine::from_board(flash, board.clone()).map_err(emu)?;
    if let Some(s) = settings {
        let seed = Machine::from_board(flash, board).map_err(emu)?;
        attach_settings(&mut m, seed, s).map_err(emu)?;
    }
    cycle.attach(&mut m)?;
    if let Some(c) = effects {
        m.start_effects(c).map_err(emu)?;
    }
    let at = m.main_loop().map_err(emu)?;
    m.run_until(&[at], BOOT_LIMIT).map_err(|e| Failure::new("emulator", format!("boot: {e}")))?;
    Ok(m)
}

/// A boot from power-on of a board drawn from the engine stores alone: the `osd_start` quirk's idle-key event before the
/// first instruction, the engine watch, then the run to the main loop.
fn boot_cell(flash: &[u8], board: Board, start: Option<&OsdStart>) -> Result<(Machine, Capture), Failure> {
    let mut m = Machine::from_board(flash, board).map_err(emu)?;
    if let Some(s) = start {
        m.post_event(&s.power_on).map_err(emu)?;
    }
    let stores = cell::boot_machine(&mut m).map_err(emu)?;
    Ok((m, Capture::cell(stores)))
}

/// The engine-only entry of the board, unless the request turns the capture off.
fn cell_of(a: &Args, board: &Board, flash: &[u8]) -> Result<Option<CellState>, Failure> {
    if a.opt_str("osd")? == Some("off") {
        return Ok(None);
    }
    let build = board.build_of(flash).map_err(emu)?.map(|b| b.id.clone());
    Ok(cell_state(&board.id, build.as_deref()))
}

/// The state bytes the record reads: those of the board's OSD map (names of the Dell's UI states for the Dell).
#[must_use]
pub(crate) fn probe(map: Option<&OsdMap>, board: &str) -> Probe {
    let names: &[(u32, &str)] = if board.starts_with("dell-up2718q") { &emu_keys::DELL_UI_NAMES } else { &[] };
    map.map_or_else(Probe::default, |m| Probe {
        ui_state: m.ui_state,
        page_var: m.page_var,
        focus_word: m.focus_word,
        names: Vec::new(),
    })
    .with_names(names)
}

/// Handles `load`.
///
/// # Errors
/// A bad request, an unreadable image, no board, or a boot that stops.
pub fn load(a: &Args, scratch: &Scratch, cache_dir: Option<&PathBuf>) -> Result<Loaded, Failure> {
    load_with(a, scratch, cache_dir, None, None)
}

/// [`load`] with the saved settings used when the request names none.
pub(crate) fn load_with(
    a: &Args,
    scratch: &Scratch,
    cache_dir: Option<&PathBuf>,
    default: Option<&Settings>,
    carried: Option<Vec<u8>>,
) -> Result<Loaded, Failure> {
    let path = a.str("image")?;
    let flash = emu_core::dump::read(path).map_err(|e| Failure::new("io", format!("{path}: {e}")))?;
    let board = tuned(board_of(a.opt_str("board")?.unwrap_or("auto"), &flash)?, a)?;
    let cycle = PowerCycle::parse(a, carried)?;
    let board = cycle.board(board)?;
    let cache = cache_for(a.opt_bool("cache")?.unwrap_or(false), cache_dir, scratch)?;
    let settings = settings_of(a, default)?;
    let effects = effects_of(a)?;
    let cell = cell_of(a, &board, &flash)?;
    let quirk = match (cell, a.opt_bool("osd_start")?.unwrap_or(true)) {
        (Some(_), true) => board.osd_start().map(|(id, s)| (id.to_owned(), s.clone())),
        _ => None,
    };
    let (mut m, capture) = if cell.is_some() {
        if settings.is_some() || effects.is_some() || cycle.active() {
            return Err(Failure::bad("settings and effects need osd off on this board"));
        }
        let (m, c) = boot_cell(&flash, board, quirk.as_ref().map(|q| &q.1))?;
        (m, Some(c))
    } else {
        let mut m = boot(&flash, board, &cache, settings.as_ref(), effects.as_ref(), &cycle)?;
        let capture = match a.opt_str("osd")?.unwrap_or("auto") {
            "off" => None,
            "auto" => Capture::install(&mut m)?,
            o => return Err(Failure::bad(format!("osd: {o:?} is not auto or off"))),
        };
        (m, capture)
    };
    let blocks = a.opt_u32("recorder_blocks")?.unwrap_or(RECORDER);
    m.record_blocks(blocks as usize);
    let mut probe = probe(capture.as_ref().and_then(Capture::map), &m.board().id);
    if let Some(s) = cell {
        probe.ui_state = s.ui_state;
    }
    let driver = Driver::start(&mut m, probe.clone(), 250).map_err(emu)?;
    let lang = a.opt_u32("lang")?.unwrap_or(0) as usize;
    let mut loaded = Loaded::new(m, flash, driver, probe, capture, lang);
    if let Some((id, start)) = quirk {
        loaded.start_keys(id, &start)?;
    }
    Ok(loaded)
}
