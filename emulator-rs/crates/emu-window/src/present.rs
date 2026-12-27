//! The window side: a [`Presenter`] shows a frame and a title. A real backend (winit with softbuffer, see
//! `backend/winit_softbuffer.rs.txt`) implements it; [`Recorder`] keeps what it was given, for headless runs and tests.

use crate::frame::Frame;

/// Shows frames in a window.
pub trait Presenter {
    /// Shows a frame.
    ///
    /// # Errors
    /// A text naming what the backend could not do.
    fn present(&mut self, f: &Frame) -> Result<(), String>;
    /// Sets the window title (the UI state text goes here as well as in the strip).
    fn set_title(&mut self, title: &str);
}

/// A presenter that records: every frame's digest, every title, and the last frame.
#[derive(Debug, Default)]
pub struct Recorder {
    /// Digest of each frame shown, in order.
    pub digests: Vec<u64>,
    /// Each title set, in order.
    pub titles: Vec<String>,
    /// The last frame.
    pub last: Option<Frame>,
}

impl Presenter for Recorder {
    fn present(&mut self, f: &Frame) -> Result<(), String> {
        self.digests.push(f.digest());
        self.last = Some(f.clone());
        Ok(())
    }

    fn set_title(&mut self, title: &str) {
        self.titles.push(title.to_owned());
    }
}
