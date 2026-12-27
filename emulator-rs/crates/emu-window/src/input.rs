//! Input: what a backend reports ([`Input`]) and what it means for the monitor ([`Controls`]): a list of buttons (the
//! on-screen panel, in order) and a keyboard table onto them. The buttons are resolved against the board's own events, so
//! a board without the Dell roles still gets a panel (its `key_press_*` names).
//!
//! Keyboard on a board that has the Dell roles (`ok up down back power button1` and `plug unplug`):
//! Enter, Space, Right = OK (`menu`); Up, W = UP (`button2`); Down, S = DOWN (`button3`); Escape, Backspace, Left = BACK
//! (`exit`); P = POWER; 1 = BUTTON1; F1 = PLUG; F2 = UNPLUG. A button is pressed while its key (or the mouse button over it)
//! is held and released when it is let go; key repeat is ignored. A key event with no Dell role (KTC and GP27U `raw_04`, ...) gets a
//! button of its own, pressed by the next free digit 1 to 9 in the order of the panel.

use emu_keys::script::key_event;

/// A key a backend can report (the ones the mapping uses; a backend maps its own key codes onto these).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Key {
    /// Enter or Return.
    Enter,
    /// Space bar.
    Space,
    /// Cursor up.
    Up,
    /// Cursor down.
    Down,
    /// Cursor left.
    Left,
    /// Cursor right.
    Right,
    /// Escape.
    Escape,
    /// Backspace.
    Backspace,
    /// A letter or digit (lower case).
    Char(char),
    /// A function key F1 to F12.
    F(u8),
}

/// What a backend reports. Mouse positions are window pixels (the frame on top, the panel below).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Input {
    /// A key went down (a repeat is a second `KeyDown` without a `KeyUp`: ignored).
    KeyDown(Key),
    /// A key went up.
    KeyUp(Key),
    /// Primary mouse button down.
    MouseDown(i32, i32),
    /// Primary mouse button up (anywhere: the held button is released).
    MouseUp(i32, i32),
    /// The pointer moved (only the open menu looks at it).
    MouseMove(i32, i32),
    /// The window lost the keyboard focus (a menu bar, a dialog, another window): every held key and button counts as let go,
    /// because the key-up that would have said so may never arrive.
    FocusLost,
    /// The window was closed.
    Close,
}

/// What a button does on the emulated board.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Target {
    /// Held key: press on down, `key_release_all` on up (the name goes through the aliases of `emu-keys`).
    Key(String),
    /// One-shot event on down (a plug or unplug).
    Event(String),
}

/// One panel button.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Button {
    /// Label on the panel (upper case).
    pub label: String,
    /// Its effect.
    pub target: Target,
}

/// The buttons of a board and the keyboard table onto them.
#[derive(Clone, Debug, Default)]
pub struct Controls {
    /// Panel buttons, left to right.
    pub buttons: Vec<Button>,
    keys: Vec<(Key, usize)>,
}

/// Dell roles: label, key name, keyboard keys.
const ROLES: [(&str, &str, &[Key]); 6] = [
    ("OK", "ok", &[Key::Enter, Key::Space, Key::Right]),
    ("UP", "up", &[Key::Up, Key::Char('w')]),
    ("DOWN", "down", &[Key::Down, Key::Char('s')]),
    ("BACK", "back", &[Key::Escape, Key::Backspace, Key::Left]),
    ("POWER", "power", &[Key::Char('p')]),
    ("BUTTON1", "button1", &[Key::Char('1')]),
];
/// The Samsung G5's six ladder codes: label, event without `key_press_`, keyboard keys. `04`, `0c` and `08` move the
/// highlight of the joystick guide to its top, left and bottom item; the physical directions, and the whole role of the
/// other three, are [U].
const LADDER: [(&str, &str, &[Key]); 6] = [
    ("UP 04", "code_04", &[Key::Up, Key::Char('w')]),
    ("LEFT 0C", "code_0c", &[Key::Left, Key::Char('a')]),
    ("DOWN 08", "code_08", &[Key::Down, Key::Char('s')]),
    ("KEY 0F", "code_0f", &[Key::Right, Key::Char('d')]),
    ("KEY 10", "code_10", &[Key::Enter, Key::Space]),
    ("KEY 80", "code_80", &[Key::Escape, Key::Backspace]),
];
/// Source events: label, event name, key.
const SOURCES: [(&str, &str, Key); 4] = [
    ("PLUG", "source_plug_dp1", Key::F(1)),
    ("UNPLUG", "source_unplug_dp1", Key::F(2)),
    ("PLUG", "source_present", Key::F(1)),
    ("UNPLUG", "source_absent", Key::F(2)),
];

impl Controls {
    /// The controls for a board with these event names (`emu board events ID`).
    #[must_use]
    pub fn for_events(events: &[String]) -> Self {
        let mut c = Self::default();
        let mut covered = Vec::new();
        for (label, name, keys) in ROLES {
            // the role name stays (it resolves through the aliases again when the key is posted)
            if let Ok(ev) = key_event(name, events) {
                covered.push(ev);
                c.add(label, Target::Key(name.to_owned()), keys);
            }
        }
        for (label, name, keys) in LADDER {
            if events.iter().any(|e| e.strip_prefix("key_press_") == Some(name)) {
                covered.push(format!("key_press_{name}"));
                c.add(label, Target::Key(name.to_owned()), keys);
            }
        }
        // every other key event gets a button of its own, so a board without the Dell roles (KTC, GP27U: EXIT and POWER but no OK,
        // UP, DOWN) can still press all its keys; the digits 1 to 9 not taken by a role press them in order
        // the Dough's menu key has no Dell role (its `ok` `up` `down` `back` resolve above, `emu-keys`)
        if let Ok(ev) = key_event("menu", events)
            && !covered.contains(&ev)
        {
            covered.push(ev);
            c.add("MENU", Target::Key("menu".to_owned()), &[Key::Char('o')]);
        }
        let taken: Vec<Key> = c.keys.iter().map(|(k, _)| *k).collect();
        let mut digits = ('1'..='9').filter(|d| !taken.contains(&Key::Char(*d)));
        for ev in events.iter().filter_map(|e| e.strip_prefix("key_press_")) {
            if !covered.iter().any(|v| v.strip_prefix("key_press_") == Some(ev)) {
                c.add(&ev.to_uppercase(), Target::Key(ev.to_owned()), digits.next().map(Key::Char).as_slice());
            }
        }
        for (label, name, key) in SOURCES {
            if events.iter().any(|e| e == name) {
                c.add(label, Target::Event(name.to_owned()), &[key]);
            }
        }
        c
    }

    fn add(&mut self, label: &str, target: Target, keys: &[Key]) {
        self.buttons.push(Button { label: label.to_owned(), target });
        let at = self.buttons.len() - 1;
        self.keys.extend(keys.iter().map(|k| (*k, at)));
    }

    /// The button a keyboard key stands for.
    #[must_use]
    pub fn button_for(&self, k: Key) -> Option<usize> {
        self.keys.iter().find(|(key, _)| *key == k).map(|(_, b)| *b)
    }

    /// The keyboard table as text, one line per button, for `--help` style output and the docs.
    #[must_use]
    pub fn describe(&self) -> Vec<String> {
        self.buttons
            .iter()
            .enumerate()
            .map(|(i, b)| {
                let keys: Vec<String> =
                    self.keys.iter().filter(|(_, at)| *at == i).map(|(k, _)| format!("{k:?}")).collect();
                format!("{}: {}", b.label, keys.join(", "))
            })
            .collect()
    }
}
