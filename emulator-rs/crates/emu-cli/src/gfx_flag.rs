//! `emu run --gfx-render DIR` and `--cell-render DIR`: the screen at the end of a run. The first models the 2D engine
//! (`emu_devices::ge`) and the OSD layers (`emu_devices::gop`), the second the scaler's character OSD
//! (`emu_osd::cell`: KTC, GP27U, Dough). Both watch from power-on; without a flag nothing is attached. The picture holds
//! vendor art, so DIR must be git-ignored. See `docs/osd.md`.

use crate::errors::usage;
use crate::osd::ensure_ignored;
use clap::Args;
use emu_machine::{EngineView, Machine};
use emu_osd::cell::{self, engine::Engine};
use emu_osd::render::{Canvas, dump};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};

/// The flags.
#[derive(Args, Debug, Clone, Default)]
pub struct GfxArgs {
    /// Write the screen at the end of the run into this folder, as `screen.png` and `screen.txt`. For menus drawn
    /// by the 2D engine (Dell UP2718Q and UP3218K, Samsung G5). The folder must be under `.mstarfw/` or a temporary
    /// folder. Not with `--cache`.
    #[arg(long, value_name = "DIR")]
    pub gfx_render: Option<PathBuf>,
    /// The same for menus made of character cells (KTC, GP27U, Dough). The order of the colours is inferred. Not
    /// with `--cache`.
    #[arg(long, value_name = "DIR", conflicts_with = "gfx_render")]
    pub cell_render: Option<PathBuf>,
}

/// An attached run.
pub struct Gfx {
    dir: PathBuf,
    /// `None`: the character OSD, whose stores stay in the machine's watch log until the end.
    view: Option<EngineView>,
}

impl GfxArgs {
    /// True if either flag was given.
    pub fn wanted(&self) -> bool {
        self.gfx_render.is_some() || self.cell_render.is_some()
    }

    /// Attaches the model and its watch to a machine that has not run yet.
    ///
    /// # Errors
    /// A directory that is not git-ignored, or a watch the machine refuses.
    pub fn attach(&self, m: &mut Machine) -> anyhow::Result<Option<Gfx>> {
        if let Some(dir) = &self.cell_render {
            ensure_ignored(dir)?;
            cell::watch(m).map_err(|e| usage(format!("--cell-render: {e}")))?;
            return Ok(Some(Gfx { dir: dir.clone(), view: None }));
        }
        let Some(dir) = &self.gfx_render else { return Ok(None) };
        ensure_ignored(dir)?;
        let view = m.attach_engine_view().map_err(|e| usage(format!("--gfx-render: {e}")))?;
        Ok(Some(Gfx { dir: dir.clone(), view: Some(view) }))
    }
}

impl Gfx {
    /// True if this run has the 2D engine attached.
    pub fn engine(&self) -> bool {
        self.view.is_some()
    }

    /// Composes the screen and writes it. The report goes to standard error (standard output may be JSON).
    ///
    /// # Errors
    /// Files that cannot be written.
    pub fn finish(&mut self, m: &mut Machine) -> anyhow::Result<()> {
        let Some(view) = &mut self.view else { return finish_cell(&self.dir, m) };
        view.note_writes(m);
        let (screen, blank) = view.screen(m);
        let (commands, skipped) = view.commands();
        let mut report = format!("engine: {commands} commands, {skipped} skipped\n{}", view.layers().describe());
        if let Some(note) = view.gradient_note() {
            let _ = writeln!(report, "{note}");
        }
        for base in blank {
            let _ =
                writeln!(report, "buffer {base:#x} was never written (emulator DRAM fill): its windows are left out");
        }
        if view.lost() > 0 {
            let _ = writeln!(report, "{} register stores past the watch limit were lost", view.lost());
        }
        let mut c = Canvas::new(screen.width as usize, screen.height as usize);
        c.buf = screen.rgba;
        write_screen(&self.dir, &c, report, "the screen shows nothing from the OSD layers; no picture written")
    }
}

fn finish_cell(dir: &Path, m: &mut Machine) -> anyhow::Result<()> {
    let lost = m.watch_hit_count().saturating_sub(m.watch_hits().len() as u64);
    let stores = cell::drain(m);
    let mut engine = Engine::default();
    engine.apply_packed(&stores);
    let (c, missing) = cell::picture(&engine);
    let mut report = format!("character OSD: {} byte stores, canvas {}x{}\n", stores.len(), c.w, c.h);
    for w in (0..cell::engine::WINDOWS).map(|i| engine.window(i)).filter(|w| w.on) {
        let _ = writeln!(report, "window {}: rect {:?}, cells from {} width {}", w.id, w.rect, w.base, w.width);
    }
    if missing > 0 {
        let _ = writeln!(report, "{missing} cells use a glyph that was never stored (drawn magenta)");
    }
    for (sel, n) in &engine.unknown {
        let _ = writeln!(report, "{n} data writes to selector {sel:#x}, which the model does not know");
    }
    if lost > 0 {
        let _ = writeln!(report, "{lost} register stores past the watch limit were lost");
    }
    write_screen(dir, &c, report, "no character OSD window is on; no picture written")
}

/// `screen.png` (cut to what is shown) and `screen.txt`.
fn write_screen(dir: &Path, c: &Canvas, mut report: String, empty: &str) -> anyhow::Result<()> {
    std::fs::create_dir_all(dir)?;
    match c.bounds() {
        Some(area) => {
            let png = dir.join("screen.png");
            std::fs::write(&png, dump::canvas_png(c, Some(area)))?;
            let digest = dump::digest(c);
            let _ = writeln!(report, "screen {}x{}, shown box {area:?}, rgba_sha256 {digest}", c.w, c.h);
            let _ = writeln!(report, "wrote {}", png.display());
        }
        None => {
            let _ = writeln!(report, "{empty}");
        }
    }
    std::fs::write(dir.join("screen.txt"), &report)?;
    eprint!("{report}");
    Ok(())
}

#[cfg(test)]
mod tests {
    use emu_osd::cell::{PORTS, PORTS_LEN};

    /// The character OSD watch keeps values, so it must stay clear of the mailbox, doorbell, release and HDCP registers.
    #[test]
    fn the_cell_watch_holds_no_protected_register() {
        let end = PORTS + PORTS_LEN;
        assert_eq!((PORTS, end), (0xa020_3800, 0xa020_3e00));
        // Register handles: mailbox bank, both doorbells, release, the two HDCP engine banks.
        for handle in [0x10_3300u32, 0x10_33ff, 0x10_0544, 0x10_054c, 0x10_0e80, 0x17_0200, 0x17_3000] {
            let byte = 0xa000_0000 + 2 * handle - (handle & 1);
            assert!(byte < PORTS || byte >= end, "{byte:#x}");
        }
    }
}
