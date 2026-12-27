//! The native menu bar. On macOS the shared menu tree (`emu_window::menu`) becomes an `NSMenu` through the `muda` crate's
//! safe API (`Menu::init_for_nsapp`); a click comes back as the item id, which `emu_window::menu::command` turns into the same
//! `Command` a key sends. No `unsafe` here: only muda's safe calls are used. The tree is rebuilt into a new menu when it
//! changes (a state, a halt, a rescan), never while it is unchanged. Elsewhere this is a stub that says there is no native bar,
//! and the window draws its own menu.
//!
//! Never run on a screen by the author: only built, and the command mapping is tested in `emu-window`.

#![allow(clippy::unnecessary_wraps, clippy::unused_self)] // the same calls on every system, a stub or not

use emu_window::menu::MenuTree;

/// Native bar on macOS.
#[cfg(target_os = "macos")]
pub(crate) mod imp {
    use super::MenuTree;
    use emu_window::menu::Item;
    use muda::{CheckMenuItem, Menu, MenuEvent, MenuItem, PredefinedMenuItem, Submenu};

    /// The menu bar of this application.
    pub(crate) struct NativeMenu {
        menu: Menu,
        shown: Option<MenuTree>,
    }

    fn label(i: &Item) -> String {
        i.shortcut.map_or_else(|| i.label.clone(), |k| format!("{}  ({k})", i.label))
    }

    fn fill(parent: &Submenu, items: &[Item]) -> Result<(), String> {
        for i in items {
            let r = if i.separator {
                parent.append(&PredefinedMenuItem::separator())
            } else if !i.children.is_empty() {
                let s = Submenu::new(label(i), true);
                fill(&s, &i.children)?;
                parent.append(&s)
            } else if let Some(on) = i.checked {
                parent.append(&CheckMenuItem::with_id(i.id.as_str(), label(i), i.enabled, on, None))
            } else {
                parent.append(&MenuItem::with_id(i.id.as_str(), label(i), i.enabled, None))
            };
            r.map_err(|e| e.to_string())?;
        }
        Ok(())
    }

    impl NativeMenu {
        /// Makes the bar object (call on the main thread, after the event loop started).
        pub(crate) fn new() -> Result<Self, String> {
            Ok(Self { menu: Menu::new(), shown: None })
        }

        /// Puts `tree` in the application's menu bar if it differs from what is there.
        pub(crate) fn sync(&mut self, tree: &MenuTree) -> Result<(), String> {
            if self.shown.as_ref() == Some(tree) {
                return Ok(());
            }
            let menu = Menu::new();
            // the first menu of a macOS bar is the application's own: it holds the system Quit (Cmd Q)
            let app = Submenu::new("emu", true);
            app.append(&PredefinedMenuItem::quit(None)).map_err(|e| e.to_string())?;
            menu.append(&app).map_err(|e| e.to_string())?;
            for m in &tree.menus {
                let s = Submenu::new(m.title, true);
                fill(&s, &m.items)?;
                menu.append(&s).map_err(|e| e.to_string())?;
            }
            menu.init_for_nsapp();
            self.menu = menu;
            self.shown = Some(tree.clone());
            Ok(())
        }

        /// The id of the next item the user chose, if any.
        pub(crate) fn poll(&self) -> Option<String> {
            MenuEvent::receiver().try_recv().ok().map(|e| e.id().0.clone())
        }
    }
}

/// No native bar on this system: the drawn menu is used.
#[cfg(not(target_os = "macos"))]
pub(crate) mod imp {
    use super::MenuTree;

    /// Placeholder.
    pub(crate) struct NativeMenu;

    impl NativeMenu {
        pub(crate) fn new() -> Result<Self, String> {
            Err("no native menu bar on this system".into())
        }

        pub(crate) fn sync(&mut self, _: &MenuTree) -> Result<(), String> {
            Ok(())
        }

        pub(crate) fn poll(&self) -> Option<String> {
            None
        }
    }
}

pub(crate) use imp::NativeMenu;
