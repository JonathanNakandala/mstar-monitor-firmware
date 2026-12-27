//! The painter of the second rule family: KTC M27P20P and Cooler Master GP27U. The loop's log carries the
//! firmware's stores into the scaler OSD engine ([`Entry::Cell`]); this replays them into `emu_osd::cell` and shows the
//! engine's picture: the firmware's own text, icons, colours and window positions on its own canvas. A rewind resets the
//! engine and replays the log from its start, so checkpoints and state files need nothing else.

use crate::sim::Painter;
use emu_osd::cell::engine::Engine;
use emu_osd::log::Entry;
use emu_osd::render::Canvas;

/// The engine and its last picture.
pub struct CellPainter {
    engine: Engine,
    canvas: Canvas,
    missing: usize,
}

impl Default for CellPainter {
    fn default() -> Self {
        Self { engine: Engine::default(), canvas: Canvas::new(0, 0), missing: 0 }
    }
}

impl Painter for CellPainter {
    fn paint(&mut self, entries: &[Entry]) -> bool {
        let mut stored = false;
        for e in entries {
            if let Entry::Cell { writes, .. } = e {
                self.engine.apply_packed(writes);
                stored = true;
            }
        }
        if !stored {
            return false;
        }
        let (f, missing) = self.engine.render();
        self.missing = missing;
        let changed = f.w != self.canvas.w || f.h != self.canvas.h || f.rgba != self.canvas.buf;
        (self.canvas.w, self.canvas.h, self.canvas.buf) = (f.w, f.h, f.rgba);
        changed
    }

    fn canvas(&self) -> &Canvas {
        &self.canvas
    }

    /// Cells of the picture whose glyph was never stored.
    fn unpainted(&self) -> u64 {
        self.missing as u64
    }

    fn reset(&mut self) {
        *self = Self::default();
    }
}
