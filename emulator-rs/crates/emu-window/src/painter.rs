//! Turning OSD log entries into a canvas: the [`Painter`] trait and the real renderer's implementation of it.

use emu_osd::log::Entry;
use emu_osd::render::{Canvas, Renderer};

/// Turns log entries into a picture.
pub trait Painter {
    /// Plays new entries; true if the canvas may have changed.
    fn paint(&mut self, entries: &[Entry]) -> bool;
    /// The canvas.
    fn canvas(&self) -> &Canvas;
    /// Primitives seen and not painted so far.
    fn unpainted(&self) -> u64 {
        0
    }
    /// Colour gradients painted so far (approximate).
    fn gradients(&self) -> u64 {
        0
    }
    /// Forgets everything painted (a loaded state: the log is then replayed from its start).
    fn reset(&mut self) {}
}

impl<P: Painter + ?Sized> Painter for Box<P> {
    fn paint(&mut self, entries: &[Entry]) -> bool {
        (**self).paint(entries)
    }

    fn canvas(&self) -> &Canvas {
        (**self).canvas()
    }

    fn unpainted(&self) -> u64 {
        (**self).unpainted()
    }

    fn gradients(&self) -> u64 {
        (**self).gradients()
    }

    fn reset(&mut self) {
        (**self).reset();
    }
}

/// A [`Renderer`] as a painter.
pub struct RendererPainter<'a>(pub Renderer<'a>);

impl Painter for RendererPainter<'_> {
    fn paint(&mut self, entries: &[Entry]) -> bool {
        self.0.play(entries, &mut |_, _, _| {});
        !entries.is_empty() // a move or a hide changes the picture too
    }

    fn canvas(&self) -> &Canvas {
        &self.0.canvas
    }

    fn reset(&mut self) {
        self.0.reset();
    }

    fn unpainted(&self) -> u64 {
        // a fill with alpha 0 is transparent on purpose, not a gap
        self.0.stats.kinds.iter().filter(|k| k.0 != emu_osd::render::FILL).map(|k| k.1 - k.2).sum()
    }

    fn gradients(&self) -> u64 {
        self.0.stats.gradients
    }
}
