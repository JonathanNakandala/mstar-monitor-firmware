//! `emu osd` and the `--osd-*` options of `emu keys`: the hook capture, the log file, and the render to PNG and ASCII
//! under a git-ignored folder (the pictures hold vendor art). See `docs/osd.md`.

use crate::cli::Image;
use crate::errors::usage;
use anyhow::Context;
use clap::{Args, Subcommand};
use emu_keys::Record;
use emu_machine::{Board, Machine};
use emu_osd::cell;
use emu_osd::gop::{self, GopEvent, GopLog};
use emu_osd::log::{Entry, OsdLog, from_json, to_json};
use emu_osd::render::{Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::textsrc::TextSource;
use emu_osd::{OsdMap, hook};
use emu_window::side::osd_map;
use std::path::{Path, PathBuf};

/// The OSD options of `emu keys`.
// The field names are the flag names (`--osd-log`, ...) so that they stay distinct when flattened into `emu keys`.
#[allow(clippy::struct_field_names)]
#[derive(Args, Debug, Clone, Default)]
pub struct OsdOpts {
    /// Write what the firmware drew to this file (`emu.osd.log/1`). Without `--osd-full` it holds no texts and
    /// cannot be drawn later.
    #[arg(long, value_name = "FILE")]
    pub osd_log: Option<PathBuf>,
    /// Keep the maker's texts in the log, so that `emu osd render` can draw it. The file must be under `.mstarfw/`
    /// or a temporary folder.
    #[arg(long, requires = "osd_log")]
    pub osd_full: bool,
    /// Write the menu as `final.png` and `final.txt` into this folder, which must be under `.mstarfw/` or a
    /// temporary folder.
    #[arg(long, value_name = "DIR")]
    pub osd_render: Option<PathBuf>,
    /// Also write a picture after every button press, not only the last one.
    #[arg(long)]
    pub osd_frames: bool,
    /// Language of the texts (0 is English).
    #[arg(long, default_value_t = 0)]
    pub osd_lang: usize,
    /// Keep only this part of the picture, `X,Y,W,H`. Default: everything that was drawn.
    #[arg(long, value_name = "X,Y,W,H", value_parser = crop)]
    pub osd_crop: Option<[usize; 4]>,
    /// Width of the text picture in characters.
    #[arg(long, default_value_t = 160)]
    pub osd_cols: usize,
    /// Show the transparent colour as a colour.
    #[arg(long)]
    pub osd_raw_key: bool,
    /// Use this file (`emu.osd.map/1`), which says where the firmware draws, instead of the board's own.
    #[arg(long, value_name = "FILE")]
    pub osd_map: Option<PathBuf>,
}

impl OsdOpts {
    /// True if any option needs the hooks.
    #[must_use]
    pub fn wanted(&self) -> bool {
        self.osd_log.is_some() || self.osd_render.is_some()
    }
}

/// A folder or file is fit for vendor-derived output only when it is under `.mstarfw/` or the system temp folder.
pub(crate) fn ensure_ignored(p: &Path) -> anyhow::Result<()> {
    let abs = std::path::absolute(p).unwrap_or_else(|_| p.to_path_buf());
    let ok = abs.components().any(|c| c.as_os_str() == ".mstarfw") || abs.starts_with(std::env::temp_dir());
    if ok {
        Ok(())
    } else {
        Err(usage(format!(
            "{}: pictures and full logs hold vendor art; write them under .mstarfw/ (git-ignored)",
            p.display()
        )))
    }
}

/// The map for a board, or the one in `--osd-map`.
pub fn map_for(opts: &OsdOpts, board: &Board) -> anyhow::Result<OsdMap> {
    match &opts.osd_map {
        Some(f) => {
            OsdMap::parse(&crate::load::read_file(f).map(|b| String::from_utf8_lossy(&b).into_owned())?).map_err(usage)
        }
        None => osd_map(board)
            .map_err(usage)?
            .ok_or_else(|| usage(format!("board {}: no OSD map; give --osd-map FILE", board.id))),
    }
}

/// The live capture of a run.
pub struct Capture {
    log: OsdLog,
    map: OsdMap,
    board: String,
    /// The second rule family: its log and text source instead of the draw-primitive hooks.
    gop: Option<(GopLog, TextSource)>,
    /// With `--osd-render` on such a board: the OSD engine stores up to each marker.
    cell: Option<CellMarks>,
}

/// Marker labels, each with the engine stores made since the one before it.
type CellMarks = std::cell::RefCell<Vec<(String, Vec<(u16, u8)>)>>;

impl Capture {
    /// Installs the hooks.
    pub fn start(m: &mut Machine, opts: &OsdOpts) -> anyhow::Result<Self> {
        if let Some(p) = &opts.osd_render {
            ensure_ignored(p)?;
        }
        if let (true, Some(p)) = (opts.osd_full, &opts.osd_log) {
            ensure_ignored(p)?;
        }
        let board = m.board().id.clone();
        let map = map_for(opts, m.board())?;
        if let Some(spec) = map.gop.and(map.text_source.clone()) {
            let text = TextSource::load(m, spec).map_err(usage)?;
            let log = gop::install(m, &map).map_err(|e| crate::exec::stop(m, e))?;
            let cell = opts.osd_render.is_some().then(CellMarks::default);
            if cell.is_some() {
                cell::watch(m).map_err(|e| crate::exec::stop(m, e))?;
            }
            return Ok(Self { log: OsdLog::new(), map, board, gop: Some((log, text)), cell });
        }
        let log = hook::install(m, &map).map_err(|e| crate::exec::stop(m, e))?;
        Ok(Self { log, map, board, gop: None, cell: None })
    }

    /// Puts a marker in the log.
    pub fn mark(&self, m: &mut Machine, label: &str, r: &Record) {
        self.log.push(Entry::Mark { label: label.to_owned(), tick: m.now().unwrap_or(0), ui: r.ui });
        if let Some((log, _)) = &self.gop {
            log.push(GopEvent::Mark { label: label.to_owned(), ui: r.ui, focus: r.focus.map(|f| f & 0xff) });
        }
        if let Some(marks) = &self.cell {
            marks.borrow_mut().push((label.to_owned(), cell::drain(m)));
        }
    }

    /// Writes the log and the pictures the options ask for; prints one line per file.
    pub fn finish(self, m: &mut Machine, flash: &[u8], opts: &OsdOpts) -> anyhow::Result<()> {
        if let Some((log, text)) = &self.gop {
            finish_gop(&self, log, text, opts)?;
            return match (&self.cell, &opts.osd_render) {
                (Some(marks), Some(dir)) => {
                    crate::window::render_cells(flash, m.board().clone(), &marks.borrow(), &cell::drain(m), dir, opts)
                }
                _ => Ok(()),
            };
        }
        let entries = self.log.entries();
        let draws = entries.iter().filter(|e| matches!(e, Entry::Draw(_))).count();
        println!("osd log: {} entries, {draws} draws ({} dropped)", entries.len(), self.log.dropped());
        if let Some(p) = &opts.osd_log {
            write_json(p, &to_json(&self.board, &entries, opts.osd_full))?;
        }
        if let Some(dir) = &opts.osd_render {
            render(flash, &entries, &self.map, dir, opts)?;
        }
        Ok(())
    }
}

/// The second family: the capture's log (window geometry, item focus and markers).
fn finish_gop(c: &Capture, log: &GopLog, text: &TextSource, opts: &OsdOpts) -> anyhow::Result<()> {
    let events = log.events();
    println!(
        "gop log: {} events; text source digest (lang {}) {}",
        events.len(),
        opts.osd_lang,
        text.digest(opts.osd_lang)
    );
    if let Some(p) = &opts.osd_log {
        write_json(p, &gop::to_json(&c.board, &events))?;
    }
    Ok(())
}

fn write_json(p: &Path, v: &serde_json::Value) -> anyhow::Result<()> {
    if let Some(d) = p.parent().filter(|d| !d.as_os_str().is_empty()) {
        std::fs::create_dir_all(d)?;
    }
    std::fs::write(p, serde_json::to_vec(v)?).with_context(|| format!("writing {}", p.display()))?;
    println!("wrote {}", p.display());
    Ok(())
}

pub(crate) fn slug(s: &str) -> String {
    s.chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect()
}

fn crop(s: &str) -> Result<[usize; 4], String> {
    let v: Vec<usize> =
        s.split(',').map(|n| n.trim().parse().map_err(|_| format!("{s:?}: want X,Y,W,H"))).collect::<Result<_, _>>()?;
    <[usize; 4]>::try_from(v).map_err(|_| format!("{s:?}: want X,Y,W,H"))
}

pub(crate) fn save(dir: &Path, stem: &str, c: &emu_osd::render::Canvas, opts: &OsdOpts) -> anyhow::Result<()> {
    let area = opts.osd_crop.map(|[x, y, w, h]| (x, y, x + w, y + h));
    std::fs::write(dir.join(format!("{stem}.png")), dump::canvas_png(c, area))?;
    std::fs::write(dir.join(format!("{stem}.txt")), dump::ascii(c, area, opts.osd_cols))?;
    println!("wrote {}/{stem}.png and .txt  rgba_sha256 {}", dir.display(), dump::digest(c));
    Ok(())
}

/// Renders `entries` from the resources of `flash` into `dir`: `final.png` and `final.txt`, and with `--osd-frames` one
/// pair per marker. Prints what was painted per primitive kind.
pub fn render(flash: &[u8], entries: &[Entry], map: &OsdMap, dir: &Path, opts: &OsdOpts) -> anyhow::Result<()> {
    let canvas = map.canvas;
    ensure_ignored(dir)?;
    std::fs::create_dir_all(dir)?;
    let res = Resources::from_flash_for(flash, map.partitions).map_err(usage)?;
    let mut r = Renderer::new(&res, canvas.0 as usize, canvas.1 as usize, opts.osd_lang);
    r.set_raw_key(opts.osd_raw_key);
    r.for_log(map, entries);
    let mut n = 0;
    let mut failed = None;
    r.play(entries, &mut |label, _, c| {
        if opts.osd_frames {
            n += 1;
            if let Err(e) = save(dir, &format!("frame_{n:02}_{}", slug(label)), c, opts) {
                failed = Some(e);
            }
        }
    });
    if let Some(e) = failed {
        return Err(e);
    }
    for (kind, seen, painted) in &r.stats.kinds {
        println!("kind {kind}: {seen} calls, {painted} painted");
    }
    if let Some(note) = r.stats.gradient_note() {
        println!("{note}");
    }
    save(dir, "final", &r.canvas, opts)
}

/// `emu osd`.
#[derive(Args, Debug)]
pub struct OsdArgs {
    /// What to do.
    #[command(subcommand)]
    pub command: OsdCommand,
}

/// The `emu osd` verbs.
#[allow(clippy::large_enum_variant)]
#[derive(Subcommand, Debug)]
pub enum OsdCommand {
    /// Draw a menu from a log made with `emu keys --osd-log FILE --osd-full`.
    #[command(after_help = "Access: reads the files you name. Writes only pictures in the folder given with `--out`.")]
    Render {
        /// Image the resources come from.
        #[command(flatten)]
        image: Image,
        /// The log.
        #[arg(long)]
        log: PathBuf,
        /// Folder for the pictures, under `.mstarfw/` or a temporary folder. `--osd-log`, `--osd-render`: no effect here.
        #[arg(long)]
        out: PathBuf,
        /// Options shared with `emu keys` (`--osd-log` and `--osd-render` are ignored here: `--out` names the folder).
        #[command(flatten)]
        opts: OsdOpts,
    },
    /// Replay a script in the menu window without showing it, for tests. The window to click in is a program of its
    /// own, `emu-window-winit` (`emulator-rs/docs/window.md`). Of the `--osd-` options only `--osd-lang`, `--osd-crop`
    /// and `--osd-map` have an effect here.
    Window(crate::window::WindowArgs),
    /// Look for the menu's drawing functions in a firmware that has no menu description.
    Discover(crate::osd_discover::DiscoverOsdArgs),
    /// Print where a board's firmware draws and keeps its menu state.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Map {
        /// Board id (`emu board list`), or a board folder.
        board: String,
    },
}

/// Runs `emu osd`.
pub fn run(a: &OsdArgs) -> anyhow::Result<u8> {
    match &a.command {
        OsdCommand::Window(w) => return crate::window::run(w),
        OsdCommand::Discover(d) => return crate::osd_discover::run(d),
        OsdCommand::Map { board } => {
            let m = map_for(&OsdOpts::default(), &crate::board::by_name(board)?)?;
            println!("{m:#x?}");
        }
        OsdCommand::Render { image, log, out, opts } => {
            let (flash, board) = crate::load::flash_and_board(image)?;
            let text = crate::load::read_file(log)?;
            let v = serde_json::from_slice(&text).map_err(|e| usage(format!("{}: {e}", log.display())))?;
            let entries = from_json(&v).map_err(usage)?;
            let map = map_for(opts, &board)?;
            render(&flash, &entries, &map, out, opts)?;
        }
    }
    Ok(0)
}
