//! `emu osd window`: the live OSD window logic of the `emu-window` crate on the cached boot. This build has no window
//! backend (the winit and softbuffer one needs an reviewed lock change, see `docs/window.md`), so the only mode is
//! `--headless SCRIPT`: the same loop, keys and panel, driven by a script of inputs, with named snapshots of the window as PNG.
//! Also the pictures `emu keys --osd-render` writes for the boards whose menu is in the scaler OSD engine.

use crate::cli::Image;
use crate::errors::usage;
use crate::osd::{OsdOpts, ensure_ignored, map_for, save, slug};
use clap::Args;
use emu_machine::cache::{BootTarget, Cache};
use emu_machine::{BOOT_LIMIT, Board, EngineView, Machine};
use emu_osd::cell::{self, engine::Engine};
use emu_osd::render::{Renderer, dump};
use emu_osd::{hook, res::Resources};
use emu_window::app::App;
use emu_window::family::Kind;
use emu_window::frame::{Frame, View};
use emu_window::models::Models;
use emu_window::present::Recorder;
use emu_window::script::Step;
use emu_window::session::{Live, LoadOpts};
use emu_window::sim::{EmuSim, Painter, RendererPainter};
use std::path::{Path, PathBuf};

/// `emu osd window`.
#[allow(clippy::struct_excessive_bools)] // one per command line switch
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only pictures in the folder given with `--out`, a report and a saved state in `.mstarfw/window/` when the firmware stops, and with `--cache`, starts saved in `.emu-cache/`."
)]
pub struct WindowArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Keep the started machine in `.emu-cache/` and continue from there next time.
    #[arg(long)]
    pub cache: bool,
    /// The script (required). Its commands (`frames`, `down`, `up`, `key`, `click`, `shot`):
    /// `emulator-rs/docs/window.md`.
    #[arg(long, value_name = "FILE")]
    pub headless: Option<PathBuf>,
    /// Plug in the sources of this `emu.source/1` file.
    #[arg(long, value_name = "FILE")]
    pub source: Option<PathBuf>,
    /// Folder for the pictures taken with `shot`, under `.mstarfw/` or a temporary folder.
    #[arg(long, value_name = "DIR")]
    pub out: Option<PathBuf>,
    /// Ticks between two pictures.
    #[arg(long, default_value_t = 500)]
    pub ticks_per_frame: u32,
    /// Ticks between two pictures while nothing changes. 0: as `--ticks-per-frame`.
    #[arg(long, default_value_t = 0)]
    pub idle_ticks: u32,
    /// Plug in a source at the start and run this many ticks. 0: plug nothing in.
    #[arg(long, default_value_t = 10_000)]
    pub settle: u32,
    /// Show the menu smaller by this whole number.
    #[arg(long, default_value_t = 1)]
    pub down: usize,
    /// How solid the menu is over the background, 0 to 63.
    #[arg(long, default_value_t = 63)]
    pub opacity: u8,
    /// Dough Spectrum One: leave out the work-around that makes its menu readable.
    #[arg(long)]
    pub no_osd_quirk: bool,
    /// Also draw the menu with the model of the 2D engine (key `e` switches).
    #[arg(long)]
    pub gfx_view: bool,
    /// Model the interrupt controller.
    #[arg(long)]
    pub irq_controller: bool,
    /// Look for a forgotten flush of the data cache (key `i` shows the findings).
    #[arg(long)]
    pub dcache: bool,
    /// With `--dcache`: check the drawing engine's reads and writes too.
    #[arg(long, requires = "dcache")]
    pub dcache_ge: bool,
    /// Say which modelled or guessed hardware the code at `LO:HI` relied on (repeatable; key `i` shows it).
    #[arg(long, value_name = "LO:HI")]
    pub trust: Vec<String>,
    /// Options shared with `emu keys` (`--osd-lang`, `--osd-crop` = the shown block, `--osd-map`).
    #[command(flatten)]
    pub opts: OsdOpts,
}

/// The models this command adds to what the loader attaches itself (`--settings`, the timer flags, delivery).
fn models(a: &WindowArgs) -> Models {
    Models {
        gfx: a.gfx_view,
        irq: a.irq_controller,
        dcache: a.dcache,
        dcache_ge: a.dcache_ge,
        trust: a.trust.clone(),
        ..Models::default()
    }
}

type Booted = (Machine, Option<EngineView>);

fn boot(a: &WindowArgs, flash: &[u8], board: &emu_machine::Board) -> anyhow::Result<Booted> {
    let models = models(a);
    if a.cache
        && !models.needs_power_on()
        && a.image.registers.is_none()
        && a.image.eeprom.is_none()
        && !a.image.eeprom_blank
        && a.image.settings.is_none()
        && !crate::timer_flag::on()
    {
        match Cache::from_env().boot(flash, board, &BootTarget::MAIN_LOOP) {
            Ok(mut b) => {
                models.start(&mut b.machine).map_err(usage)?;
                return Ok((b.machine, None));
            }
            Err(e) => eprintln!("snapshot cache: {e}; booting for real"),
        }
    }
    let mut m = crate::load::machine(&a.image)?;
    let view = models.attach(flash, &mut m).map_err(usage)?;
    m.main_loop().and_then(|at| m.run_until(&[at], BOOT_LIMIT)).map_err(|e| crate::exec::stop(&m, e))?;
    models.start(&mut m).map_err(usage)?;
    Ok((m, view))
}

/// Runs `emu osd window`.
pub fn run(a: &WindowArgs) -> anyhow::Result<u8> {
    let Some(script) = &a.headless else {
        return Err(usage(
            "no window backend in emu-cli: give --headless SCRIPT, or run the emu-window-winit binary (docs/window.md)",
        ));
    };
    if let Some(d) = &a.out {
        ensure_ignored(d)?;
        std::fs::create_dir_all(d)?;
    }
    let steps = emu_window::script::parse(&String::from_utf8_lossy(&crate::load::read_file(script)?))
        .map_err(|e| usage(format!("{}: {e}", script.display())))?;
    let (flash, board) = crate::load::flash_and_board(&a.image)?;
    let loader = |k: Kind| matches!(k, Kind::Cell | Kind::Samsung);
    let support = emu_window::family::support_of(&board, None).map_err(usage)?;
    // The Samsung's row depends on the build, which the loader finds.
    let samsung = emu_window::family::support(&board.id).filter(|_| support.is_none());
    if a.opts.osd_map.is_none() && support.as_ref().or(samsung.as_ref()).is_some_and(|s| loader(s.kind)) {
        return drive(a, loaded_app(a)?, &steps);
    }
    let (mut m, engine) = boot(a, &flash, &board)?;
    let map = map_for(&a.opts, m.board())?;
    let m_board = m.board().id.clone();
    let log = hook::install(&mut m, &map).map_err(|e| crate::exec::stop(&m, e))?;
    let res = Resources::from_flash_for(&flash, map.partitions).map_err(usage)?;
    let mut renderer = Renderer::new(&res, map.canvas.0 as usize, map.canvas.1 as usize, a.opts.osd_lang);
    renderer.for_map(&map);
    let painter = RendererPainter(renderer);
    let sim = EmuSim::new(m, log, crate::keys::probe(Some(&map))).map_err(|e| usage(e.to_string()))?;
    let mut sim = sim.with_engine(engine);
    sim.set_image(&flash);
    sim.record(true);
    let mut view = support
        .filter(|_| map.board == m_board)
        .or_else(|| emu_window::family::support(&map.board))
        .map_or(View::DELL_MENU, |s| s.view);
    view.crop = a.opts.osd_crop.unwrap_or(view.crop);
    view.down = a.down.max(1);
    view.opacity = a.opacity;
    let mut app = App::new(sim, painter, view, a.ticks_per_frame);
    app.set_idle_ticks(a.idle_ticks);
    app.set_idle_ui(map.idle_ui.clone());
    app.use_default_window_dir(); // a halt writes its report under .mstarfw/window if there is one
    app.set_source_board(&map.board);
    app.set_current_profile(a.image.settings.clone());
    if a.settle > 0 {
        app.post("source_plug_dp1").and_then(|()| app.advance(a.settle)).map_err(usage)?;
    }
    drive(a, app, &steps)
}

/// The boards this command has no own assembly for load as the live window does: those whose menu is in the scaler OSD
/// engine (a boot from power-on, since the picture needs the stores made before the main loop) and the Samsung (its own
/// fonts, keys and start-up source).
fn loaded_app(a: &WindowArgs) -> anyhow::Result<Live> {
    let opts = LoadOpts {
        ticks: a.ticks_per_frame,
        idle: a.idle_ticks,
        settle: a.settle,
        down: a.down,
        opacity: a.opacity,
        crop: a.opts.osd_crop,
        lang: a.opts.osd_lang,
        cache: a.cache,
        quirk: !a.no_osd_quirk,
        models: Models {
            settings: a.image.settings.clone(),
            timer: crate::timer_flag::on(),
            watchdog: crate::timer_flag::watchdog(),
            ..models(a)
        },
        ..LoadOpts::default()
    };
    emu_window::session::load(&a.image.flash, &opts).map_err(usage)
}

/// Runs the script on a settled loop.
fn drive<P: Painter>(a: &WindowArgs, mut app: App<EmuSim, P>, steps: &[Step]) -> anyhow::Result<u8> {
    for line in app.controls.describe() {
        println!("button {line}");
    }
    if let Some(f) = &a.source {
        app.open_source(f).map_err(usage)?;
    }
    let out = a.out.clone();
    let mut shot = |name: &str, f: &Frame| {
        println!("shot {name} {}x{} fnv64 {:016x}", f.w, f.h, f.digest());
        if let Some(d) = &out {
            let _ = std::fs::write(d.join(format!("{name}.png")), dump::png(&f.rgba(), f.w, f.h));
        }
    };
    let mut rec = Recorder::default();
    emu_window::script::run(&mut app, &mut rec, steps, &mut shot).map_err(usage)?;
    println!("done {} frames presented, status {}", rec.digests.len(), app.status_line());
    Ok(0)
}

/// One picture per marker (with `--osd-frames`) and the final one, as the OSD engine shows them. The session's machine
/// was already booted (perhaps from the snapshot cache), so the stores from power-on come from a second boot of the image.
pub(crate) fn render_cells(
    flash: &[u8],
    board: Board,
    marks: &[(String, Vec<(u16, u8)>)],
    rest: &[(u16, u8)],
    dir: &Path,
    opts: &OsdOpts,
) -> anyhow::Result<()> {
    ensure_ignored(dir)?;
    std::fs::create_dir_all(dir)?;
    let mut engine = Engine::default();
    engine.apply_packed(&cell::boot(flash, board).map_err(usage)?.1);
    for (n, (label, stores)) in marks.iter().enumerate() {
        engine.apply_packed(stores);
        let (c, missing) = cell::picture(&engine);
        println!("frame {n:02} {label}: {missing} cells without a glyph");
        if opts.osd_frames {
            save(dir, &format!("frame_{:02}_{}", n + 1, slug(label)), &c, opts)?;
        }
    }
    engine.apply_packed(rest);
    save(dir, "final", &cell::picture(&engine).0, opts)
}
