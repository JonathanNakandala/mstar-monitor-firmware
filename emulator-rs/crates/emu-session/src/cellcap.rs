//! The capture of a board whose menu is in the scaler OSD engine and has no OSD map (the Dough Spectrum One): the stores
//! into the engine's banks 0xa0203800..0xa0203dff, values included, from power-on, and nothing else (`emu_osd::cell`). The
//! watch is the session's only one then: `watch` is refused, since the machine keeps one list of hits.

use emu_machine::Machine;
use emu_osd::cell::{self, engine::Engine};
use emu_osd::render::Canvas;

/// The stores so far and the engine they were last played into.
pub(crate) struct CellLog {
    stores: Vec<(u16, u8)>,
    /// Stores made before the first main-loop call: a restore never goes behind them.
    boot: usize,
    engine: Engine,
    played: usize,
}

impl CellLog {
    /// A log that starts with the stores of the boot.
    pub(crate) fn new(boot: Vec<(u16, u8)>) -> Self {
        Self { boot: boot.len(), stores: boot, engine: Engine::default(), played: 0 }
    }

    /// Takes what the watch saw.
    pub(crate) fn absorb(&mut self, m: &mut Machine) {
        if !m.watch_hits().is_empty() {
            self.stores.extend(cell::drain(m));
        }
    }

    /// Stores so far.
    pub(crate) fn len(&self) -> usize {
        self.stores.len()
    }

    /// Forgets the stores after the first `n` (a state was restored); the boot's stay.
    pub(crate) fn truncate(&mut self, n: usize) {
        self.stores.truncate(n.max(self.boot));
        if self.played > self.stores.len() {
            (self.engine, self.played) = (Engine::default(), 0);
        }
    }

    /// The engine's picture now.
    pub(crate) fn picture(&mut self) -> Canvas {
        self.engine.apply_packed(self.stores.get(self.played..).unwrap_or_default());
        self.played = self.stores.len();
        cell::picture(&self.engine).0
    }
}
