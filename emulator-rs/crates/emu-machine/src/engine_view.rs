//! The 2D engine (`emu_devices::ge`) and the OSD layers (`emu_devices::gop`) as one opt-in view of a machine: what
//! `emu run --gfx-render` and the window's `--gfx-view` share. Attach at power-on (the set-up stores and the palette come
//! during the boot); it takes the machine's watch log, so it cannot share a machine with another user of that log.

use crate::machine::Machine;
use crate::observe::{WATCH_WRITE, WatchAction};
use emu_core::EmuResult;
use emu_devices::ge::gradient::APPROXIMATE;
use emu_devices::ge::{Ge, State};
use emu_devices::gop::{self, Gop, Screen};
use std::cell::RefCell;
use std::rc::Rc;

/// Most layer register stores kept between two calls of [`EngineView::note_writes`].
const WATCH_CAP: usize = 4_000_000;
/// Uncached DRAM alias.
const DRAM: u32 = 0x8000_0000;

/// The engine's state and the layer registers seen so far.
#[derive(Debug)]
pub struct EngineView {
    state: Rc<RefCell<State>>,
    layers: Gop,
    seen: u64,
    lost: u64,
}

impl Machine {
    /// Attaches the engine and the register watch.
    ///
    /// # Errors
    /// A watch the machine refuses.
    pub fn attach_engine_view(&mut self) -> EmuResult<EngineView> {
        let state = Rc::new(RefCell::new(State::default()));
        self.add_port(Box::new(Ge::new(self.map.dram(), Rc::clone(&state))));
        self.set_watch_cap(WATCH_CAP);
        self.add_watch(gop::BASE, gop::LEN, WATCH_WRITE, WatchAction::Log)?;
        Ok(EngineView { state, layers: Gop::default(), seen: 0, lost: 0 })
    }
}

impl EngineView {
    /// Takes in the layer stores since the last call and empties the watch log.
    pub fn note_writes(&mut self, m: &mut Machine) -> bool {
        let count = m.watch_hit_count();
        let new = count.saturating_sub(self.seen);
        self.seen = count;
        for h in m.watch_hits() {
            self.layers.note(h.addr, h.size.into(), h.value.unwrap_or(0));
        }
        self.lost += new.saturating_sub(m.watch_hits().len() as u64);
        m.clear_watch_hits();
        new > 0
    }

    /// Forgets the engine's command log (a long session would grow it without bound); true if it had any.
    pub fn trim_commands(&mut self) -> bool {
        let mut state = self.state.borrow_mut();
        let any = !state.commands.is_empty();
        state.commands.clear();
        any
    }

    /// Engine commands in the log, and how many of them were skipped.
    #[must_use]
    pub fn commands(&self) -> (usize, usize) {
        let state = self.state.borrow();
        (state.commands.len(), state.commands.iter().filter(|c| c.skipped.is_some()).count())
    }

    /// Colour gradients the engine drew since power-on: these are approximate (`emu_devices::ge::gradient`).
    #[must_use]
    pub fn gradients(&self) -> u64 {
        self.state.borrow().gradients
    }

    /// One line for a report that holds gradients, `None` if there is none.
    #[must_use]
    pub fn gradient_note(&self) -> Option<String> {
        let n = self.gradients();
        (n > 0).then(|| format!("gradients: {n} drawn, {APPROXIMATE}"))
    }

    /// Layer stores that did not fit the watch log.
    #[must_use]
    pub fn lost(&self) -> u64 {
        self.lost
    }

    /// The layer registers.
    #[must_use]
    pub fn layers(&self) -> &Gop {
        &self.layers
    }

    /// Puts earlier layer registers back (a restored snapshot does not hold them).
    pub fn set_layers(&mut self, layers: Gop) {
        self.layers = layers;
    }

    /// The panel picture now, and the buffers left out because nothing ever wrote them.
    #[must_use]
    pub fn screen(&self, m: &Machine) -> (Screen, Vec<u32>) {
        self.layers.screen_without_fill(|at, len| m.read_memory(DRAM.wrapping_add(at), len).ok(), emu_bus::map::FILL)
    }
}
