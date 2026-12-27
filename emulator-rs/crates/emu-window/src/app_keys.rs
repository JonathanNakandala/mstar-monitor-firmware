//! The loop's own keys and the drawn menu's pointer: what turns into a [`Command`] before the monitor's buttons
//! see it.

use crate::app::{App, Flow};
use crate::command::keymap;
use crate::input::Key;
use crate::menu;
use crate::menu_draw::Nav;
use crate::sim::{Painter, Sim};

impl<S: Sim, P: Painter> App<S, P> {
    /// A key: the open menu takes it, else the loop's own keys; false if it is for the monitor's buttons.
    pub(crate) fn loop_key(&mut self, k: Key) -> Option<Flow> {
        if self.boards.ui.open && k != Key::Char('m') {
            let tree = self.menu_tree();
            let nav = self.boards.ui.key(&tree, k);
            self.dirty = true;
            return Some(self.nav(nav));
        }
        if let Some(f) = self.ddc_key(k) {
            return Some(f);
        }
        keymap(k).map(|c| self.dispatch(c))
    }

    fn nav(&mut self, n: Nav) -> Flow {
        match n {
            Nav::Run(id) => menu::command(&id).map_or(Flow::Continue, |c| self.dispatch(c)),
            Nav::Stay => Flow::Continue,
        }
    }

    /// A pointer move or click on the menu; `None` if it is not the menu's.
    pub(crate) fn menu_pointer(&mut self, x: i32, y: i32, click: bool) -> Option<Flow> {
        if !click && !self.boards.ui.open {
            return None;
        }
        let tree = self.menu_tree();
        self.dirty = true;
        if !click {
            self.boards.ui.hover(&tree, x, y);
            return Some(Flow::Continue);
        }
        let nav = self.boards.ui.click(&tree, x, y)?;
        Some(self.nav(nav))
    }
}
