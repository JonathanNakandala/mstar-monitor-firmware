//! Loading a firmware image into a running loop: one function, [`load`], that both the command line of the window and the
//! menu's `Select Firmware Image` call. It reads the file, picks the board profile by the same identity rule the library scan
//! used (or takes `--board`), boots through the snapshot cache, installs the OSD hooks and resources, and returns a settled
//! loop. Nothing here widens what the loaders accept: the board profiles and the OSD map decide, and a refusal comes back as
//! the reason. Offline: the machine and its fake peers only.

use crate::app::App;
use crate::cell_painter::CellPainter;
use crate::family::{Kind, Support, support_of};
use crate::models::Models;
use crate::sim::{EmuSim, Painter, RendererPainter};
use crate::source_panel::Panel;
use emu_machine::cache::{BootTarget, Cache};
use emu_machine::{BOOT_LIMIT, Board, Decision, EngineView, Machine, OsdStart, embedded};
use emu_osd::render::Renderer;
use emu_osd::{cell, hook, res::Resources};
use std::path::Path;
use std::rc::Rc;

/// The loop over the real emulator; the painter owns its resources, so the loop can be replaced as a whole.
pub type Live = App<EmuSim, Box<dyn Painter>>;

/// How to load and what to start with.
#[derive(Clone, Debug)]
#[allow(clippy::struct_excessive_bools)] // independent command-line switches
pub struct LoadOpts {
    /// The board profile to use; `None`: the one the image's identity checks pick.
    pub board: Option<String>,
    /// Boot through the snapshot cache.
    pub cache: bool,
    /// Ticks per redraw.
    pub ticks: u32,
    /// Ticks per redraw once the picture is quiet.
    pub idle: u32,
    /// Ticks to run after the start-up plug.
    pub settle: u32,
    /// Shrink factor of the view.
    pub down: usize,
    /// OSD opacity 0 to 63.
    pub opacity: u8,
    /// Crop of the canvas: x, y, w, h.
    pub crop: Option<[usize; 4]>,
    /// OSD language.
    pub lang: usize,
    /// Flight recorder on.
    pub recorder: bool,
    /// Ticks between rolling checkpoints.
    pub auto: u32,
    /// Show the "OK again for menu" hint while the Dell shortcut bar is up.
    pub hint: bool,
    /// The opt-in models; the default attaches nothing.
    pub models: Models,
    /// Apply the board's `osd_start` quirk (its start-up key presses), if it has one.
    pub quirk: bool,
}

impl Default for LoadOpts {
    fn default() -> Self {
        Self {
            board: None,
            cache: true,
            ticks: 500,
            idle: 10,
            settle: 10_000,
            down: 1,
            opacity: 63,
            crop: None,
            lang: 0,
            recorder: true,
            auto: 5000,
            hint: true,
            models: Models::default(),
            quirk: true,
        }
    }
}

fn pick_board(flash: &[u8], want: Option<&str>) -> Result<Board, String> {
    if let Some(id) = want {
        return Board::find(id).map_err(|e| e.to_string());
    }
    match Board::detect_embedded(flash).map_err(|e| e.to_string())? {
        Decision::Matched(m) => embedded(&m.board).map_err(|e| e.to_string()),
        Decision::Ambiguous(ids) => Err(format!("ambiguous image: {}", ids.join(", "))),
        Decision::Unknown(why) => Err(why),
    }
}

/// A machine at the main loop with the opt-in models on it (those of power-on mean a real boot), and the engine view.
fn boot(flash: &[u8], board: Board, cache: bool, models: &Models) -> Result<(Machine, Option<EngineView>), String> {
    if cache && !models.needs_power_on() {
        match Cache::from_env().boot(flash, &board, &BootTarget::MAIN_LOOP) {
            Ok(b) => return Ok((b.machine, None)),
            Err(e) => eprintln!("snapshot cache: {e}; booting for real"),
        }
    }
    let mut m = Machine::from_board(flash, board).map_err(|e| e.to_string())?;
    let view = models.attach(flash, &mut m)?;
    m.main_loop().and_then(|at| m.run_until(&[at], BOOT_LIMIT)).map_err(|e| format!("boot: {e}"))?;
    Ok((m, view))
}

/// The Dell's names of UI state values (the other boards' states are named by number only).
const DELL_NAMES: [(u32, &str); 8] = [
    (0x10, "picture"),
    (0x17, "shortcut-bar"),
    (0x18, "main-menu"),
    (0x1c, "panel"),
    (0x20, "menu-panel"),
    (0x21, "personalize-panel"),
    (0x22, "others-panel"),
    (0x02, "no-signal"),
];

fn probe(sup: &Support) -> emu_keys::Probe {
    let names: &[(u32, &str)] = if sup.kind == Kind::Dell { &DELL_NAMES } else { &[] };
    emu_keys::Probe {
        ui_state: sup.ui_state,
        page_var: sup.map.as_ref().and_then(|m| m.page_var),
        focus_word: sup.map.as_ref().and_then(|m| m.focus_word),
        names: names.iter().map(|(v, n)| (*v, (*n).to_owned())).collect(),
    }
}

/// The string table of the window's language `lang` (0 is English). The Samsung's table 0 is German and 1 English, and the
/// firmware's own words on the screen are English [C run].
fn string_table(kind: Kind, lang: usize) -> usize {
    match (kind, lang) {
        (Kind::Samsung, 0 | 1) => 1 - lang,
        _ => lang,
    }
}

/// What a board's loop is made of: the machine booted, the OSD hooks or the engine watch, the sim and the painter.
fn assemble(flash: &[u8], board: Board, sup: &Support, o: &LoadOpts) -> Result<(EmuSim, Box<dyn Painter>), String> {
    if sup.kind == Kind::Cell {
        // the palette and part of the font are stored before the main loop: a boot from power-on, not the snapshot cache
        if o.models.gfx {
            return Err("--gfx-view: this board's menu is in the scaler OSD engine, not drawn by the 2D engine".into());
        }
        let mut m = Machine::from_board(flash, board).map_err(|e| e.to_string())?;
        o.models.attach(flash, &mut m)?;
        if let Some((_, start)) = m.board().osd_start() {
            // before the first instruction: the key registers read 0 until written, which is two held keys
            let event = start.power_on.clone();
            m.post_event(&event).map_err(|e| e.to_string())?;
        }
        let stores = cell::boot_machine(&mut m)?;
        o.models.start(&mut m)?;
        let sim = EmuSim::new(m, emu_osd::OsdLog::new(), probe(sup)).map_err(|e| e.to_string())?;
        return Ok((sim.with_cell(stores), Box::new(CellPainter::default())));
    }
    let map = sup.map.as_ref().ok_or("this board has no OSD map")?;
    let (mut m, view) = boot(flash, board, o.cache, &o.models)?;
    o.models.start(&mut m)?;
    let log = hook::install(&mut m, map).map_err(|e| e.to_string())?;
    let res = Rc::new(Resources::from_flash_for(flash, map.partitions)?);
    let mut renderer =
        Renderer::shared(res, map.canvas.0 as usize, map.canvas.1 as usize, string_table(sup.kind, o.lang));
    renderer.for_map(map);
    let painter = RendererPainter(renderer);
    let sim = EmuSim::new(m, log, probe(sup)).map_err(|e| e.to_string())?;
    Ok((sim.with_engine(view), Box::new(painter)))
}

/// The `osd_start` quirk: wait, then each key down for the hold and up for the gap, painted as it goes.
fn start_keys(app: &mut Live, start: &OsdStart) -> Result<(), String> {
    app.advance(start.settle_ticks)?;
    for key in &start.keys {
        app.tap_now(key, start.hold_ticks, start.gap_ticks)?;
    }
    Ok(())
}

/// Loads `path` and returns a settled loop (start-up plug posted, `settle` ticks run, the start state kept for `Reset`).
///
/// # Errors
/// The file cannot be read, no board profile (or an ambiguous one) matches, the board is not one the window shows
/// ([`crate::family`]), or the boot fails; the text says which.
pub fn load(path: &Path, o: &LoadOpts) -> Result<Live, String> {
    let flash = emu_core::dump::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let board = o.models.board(pick_board(&flash, o.board.as_deref())?);
    let id = board.id.clone();
    let build = board.build_of(&flash).map_err(|e| e.to_string())?.map(|b| b.id.clone());
    let sup = support_of(&board, build.as_deref())?.ok_or_else(|| {
        if board.in_folder() {
            return board.not_yet("menu map", "osd.json");
        }
        format!("board {id}: no OSD map for this image (the window shows the Dell, UP3218K, KTC, GP27U and Samsung G5)")
    })?;
    let sources = Panel::with_map(crate::side::source_map(&board)?);
    let start = board.osd_start().map(|(id, s)| (id.to_owned(), s.clone()));
    let (mut sim, painter) = assemble(&flash, board, &sup, o)?;
    sim.set_image(&flash);
    sim.record(o.recorder);
    let mut view = sup.view;
    view.crop = o.crop.unwrap_or(view.crop);
    view.down = o.down.max(1);
    view.opacity = o.opacity;
    let mut app = App::new(sim, painter, view, o.ticks);
    app.set_source_panel(sources);
    app.set_idle_ticks(o.idle);
    app.set_idle_ui(sup.idle_ui.clone());
    app.set_timeout_ui(emu_osd::cellstate::cell_state(&id, build.as_deref()).and_then(|s| s.timeout_ui));
    app.set_auto_checkpoints(o.auto);
    app.set_hint(o.hint);
    app.set_true_hold(sup.kind == Kind::Samsung);
    app.use_default_window_dir();
    // the Samsung needs its source whatever the settle: without it no key does anything
    if o.settle > 0 || sup.min_settle > 0 {
        app.post(sup.startup).and_then(|()| app.advance(o.settle.max(sup.min_settle)))?;
    }
    match &start {
        Some((quirk, start)) if o.quirk => {
            eprintln!(
                "board {id}: WORKAROUND quirk {quirk}: {} start-up key presses ({}) reload the menu layout; no memory is changed",
                start.keys.len(),
                start.keys.join(" ")
            );
            start_keys(&mut app, start)?;
            app.set_quirk_label(quirk);
        }
        Some((quirk, _)) => eprintln!("board {id}: quirk {quirk} is off: menu text may be unreadable"),
        None => {}
    }
    app.mark_start();
    app.set_current_firmware(path.to_path_buf());
    app.set_current_profile(o.models.settings.clone());
    app.set_can_switch(true);
    Ok(app)
}
