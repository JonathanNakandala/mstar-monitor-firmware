//! The backend's part of the menu: what a command asks beyond the loop (load another image, show a file, close), the
//! native menu bar's sync and polling, and the window resize after an image switch. Child module of `backend`: it works on
//! the same `Backend`.

use super::{Backend, MENU_EVERY};
use crate::native_menu::NativeMenu;
use emu_window::command::Outcome;
use emu_window::menu;
use emu_window::sim::{Painter, Sim};
use std::path::Path;
use winit::dpi::PhysicalSize;
use winit::event_loop::ActiveEventLoop;

/// Shows `p` in the file manager (macOS: Finder), else prints where it is. Local only: no network.
fn reveal(p: &Path) {
    #[cfg(target_os = "macos")]
    if std::process::Command::new("open").arg("-R").arg(p).spawn().is_ok() {
        return;
    }
    eprintln!("report: {}", p.display());
}

impl<S: Sim, P: Painter> Backend<S, P> {
    /// Chooses the menu: the system's bar if asked for and there is one, else the window's own bar.
    pub(super) fn start_menu(&mut self) {
        if self.opts.native_menu {
            match NativeMenu::new() {
                Ok(n) => self.native = Some(n),
                Err(e) => eprintln!("menu: {e}; drawing the menu in the window"),
            }
        }
        self.app.set_menu_bar(self.native.is_none());
        self.sync_menu();
    }

    /// Puts the loop's menu state into the native bar (a no-op when it has not changed or there is none).
    pub(super) fn sync_menu(&mut self) {
        let Some(n) = self.native.as_mut() else { return };
        if let Err(e) = n.sync(&self.app.menu_tree()) {
            eprintln!("menu: {e}; drawing the menu in the window");
            self.native = None;
            self.app.set_menu_bar(true);
        }
    }

    /// Frame hook: looks at the menu state every [`MENU_EVERY`] redraws.
    pub(super) fn menu_frame(&mut self) {
        if self.frames.is_multiple_of(MENU_EVERY) {
            self.sync_menu();
        }
    }

    /// After an input or a command: the screenshot, an outcome for the backend, the menu state.
    pub(super) fn after(&mut self, el: &ActiveEventLoop) {
        if self.app.take_shot() {
            match crate::shot::save(&self.app.window_frame()) {
                Ok(p) => eprintln!("screenshot: {}", p.display()),
                Err(e) => eprintln!("screenshot: {e}"),
            }
        }
        if let Some(o) = self.app.take_outcome() {
            self.outcome(el, o);
        }
        self.sync_menu();
        if self.app.view_scale() != self.applied {
            self.applied = self.app.view_scale();
            self.resize();
        }
    }

    fn outcome(&mut self, el: &ActiveEventLoop, o: Outcome) {
        match o {
            Outcome::Done => {}
            Outcome::Exit => el.exit(),
            Outcome::Reveal(p) => reveal(&p),
            Outcome::Firmware(p) => self.switch(&p, None),
            Outcome::Profile(profile) => match self.app.current_firmware().map(Path::to_path_buf) {
                Some(p) => self.switch(&p, profile.as_deref()),
                None => self.app.notice("NO IMAGE TO BOOT AGAIN"),
            },
        }
    }

    /// Loads `p` through the shared loader and swaps the loop; a refusal is shown in the strip and the old loop keeps running.
    fn switch(&mut self, p: &Path, profile: Option<&Path>) {
        let Some(load) = self.loader.as_mut() else { return };
        eprintln!("loading {} (a first boot of an image takes a while)", p.display());
        match load(p, profile) {
            Ok(new) => {
                self.app.swap_in(new);
                self.reported = None;
                self.resize();
                self.app.notice("LOADED A NEW IMAGE");
                eprintln!("running {}", p.display());
            }
            Err(e) => {
                eprintln!("firmware: {e}");
                self.app.notice(&format!("LOAD REFUSED: {e}"));
            }
        }
    }

    /// Sizes the window for the zoom (fit keeps whatever size the user gave it).
    pub(super) fn resize(&self) {
        let Some(w) = &self.window else { return };
        let (fw, fh) = self.app.window_size();
        if let Some((pw, ph)) = self.app.view_scale().wanted_size((fw as usize, fh as usize), w.scale_factor()) {
            let _ = w.request_inner_size(PhysicalSize::new(pw, ph));
        }
    }

    /// Runs the native menu's clicks.
    pub(super) fn poll_menu(&mut self, el: &ActiveEventLoop) {
        while let Some(id) = self.native.as_ref().and_then(NativeMenu::poll) {
            match menu::command(&id).map(|c| self.app.run(c)) {
                Some(Ok(o)) => self.outcome(el, o),
                Some(Err(e)) => self.app.notice(&e),
                None => {}
            }
            self.after(el);
        }
    }
}
