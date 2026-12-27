//! The read side of the loop: the status line, the window frame, presenting it, and where a headless click goes.

use crate::app::App;
use crate::command::Zoom;
use crate::frame::Frame;
use crate::present::Presenter;
use crate::scale::{ScaleMode, ViewScale};
use crate::sim::{Painter, Sim};

impl<S: Sim, P: Painter> App<S, P> {
    /// `len` bytes of the machine's memory at `addr` (diagnostics and tests), `None` if the sim cannot say.
    #[must_use]
    pub fn peek(&self, addr: u32, len: usize) -> Option<Vec<u8>> {
        self.sim.peek(addr, len)
    }

    /// The status line as the strip and the title show it.
    #[must_use]
    pub fn status_line(&self) -> String {
        self.status.line_with(&self.extra)
    }

    /// The window frame now: the OSD, the buttons (the held one lit) and the status line.
    #[must_use]
    pub fn window_frame(&self) -> Frame {
        let labels: Vec<&str> = self.controls.buttons.iter().map(|b| b.label.as_str()).collect();
        let mut osd = self.picture();
        if let Some(lines) = self.findings_lines() {
            crate::help::overlay(&mut osd, lines);
        }
        if self.help {
            let mut lines = self.controls.describe();
            lines.extend(crate::help::LOOP_KEYS.iter().map(|s| (*s).to_owned()));
            crate::help::overlay(&mut osd, &lines);
        }
        if let Some(lines) = self.ddc_lines() {
            crate::help::overlay(&mut osd, &lines);
        }
        let ui = self.menu_ui();
        if ui.bar || ui.open {
            ui.draw(&self.menu_tree(), &mut osd);
        }
        self.layout.draw(&osd, &labels, self.held(), &self.status_line())
    }

    /// Presents the window if anything changed since the last call (frame, held button, status).
    ///
    /// # Errors
    /// The presenter failed.
    pub fn render(&mut self, p: &mut dyn Presenter) -> Result<(), String> {
        if !self.dirty {
            return Ok(());
        }
        p.present(&self.window_frame())?;
        p.set_title(&format!("emu OSD  {}", self.status_line()));
        self.dirty = false;
        Ok(())
    }

    /// The centre of a button's rectangle, by label: where a headless click goes.
    #[must_use]
    pub fn button_centre(&self, label: &str) -> Option<(i32, i32)> {
        let i = self.controls.buttons.iter().position(|b| b.label.eq_ignore_ascii_case(label))?;
        self.layout.rect(i).map(|r| (r[0] + r[2] / 2, r[1] + r[3] / 2))
    }

    /// The label of the panel button under a frame pixel (for the key and click debug line).
    #[must_use]
    pub fn button_label_at(&self, x: i32, y: i32) -> Option<String> {
        self.controls.buttons.get(self.layout.hit(x, y)?).map(|b| b.label.clone())
    }

    /// How the frame is scaled into the window now.
    #[must_use]
    pub fn view_scale(&self) -> ViewScale {
        self.boards.scale
    }

    pub(crate) fn zoom(&mut self, z: Zoom) {
        let v = self.boards.scale;
        self.boards.scale = match z {
            Zoom::Times(n) => ViewScale { mode: ScaleMode::Zoom(n.clamp(1, crate::scale::MAX_ZOOM)), ..v },
            Zoom::In => v.step(true),
            Zoom::Out => v.step(false),
            Zoom::Fit => ViewScale { mode: ScaleMode::Fit, ..v },
        };
        self.dirty = true;
    }

    pub(crate) fn smooth(&mut self) {
        self.boards.scale.smooth = !self.boards.scale.smooth;
        self.dirty = true;
    }
}
