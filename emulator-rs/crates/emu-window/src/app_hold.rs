//! The held button of the loop: posting a key or event, the queue behind it, and how long the firmware sees it down.
//! A button is down in the firmware for one run of ticks however long the user holds it (the firmware repeats a held key by
//! itself, one menu step per few hundred ticks, which at 500 ticks a redraw moved the menu once per redraw); a button held on
//! goes down again after [`REPEAT_DELAY`] redraws and then every [`REPEAT_EVERY`], like the monitor's own slow auto-repeat.

use crate::app::App;
use crate::hold::{Held, HoldMode, MIN_PRESS_TICKS, PRESS_TICKS, QUEUE, REPEAT_DELAY, REPEAT_EVERY, Source};
use crate::input::Target;
use crate::sim::{Painter, Sim};

impl<S: Sim, P: Painter> App<S, P> {
    /// Posts the held button's key or event now.
    pub(crate) fn start(&mut self, mut h: Held) {
        let Some(b) = self.controls.buttons.get(h.button).cloned() else { return };
        self.more_input(&format!("{:?}", b.target));
        let r = match &b.target {
            Target::Key(n) => {
                h.key = true;
                self.sim.press(n)
            }
            Target::Event(n) => self.source_event(n),
        };
        match r {
            Ok(()) => self.held = Some(h),
            Err(e) => self.fail(&e),
        }
        self.quiet = 0;
        self.dirty = true;
    }

    pub(crate) fn press(&mut self, button: usize, source: Source) {
        let h = Held { source, button, key: false, down_ticks: 0, released: false, up: false, frames: 0 };
        match &self.held {
            None if self.extra.halted.is_none() => self.start(h),
            Some(c) if c.source == source => {} // a repeat
            Some(_) if self.queue.len() < QUEUE => self.queue.push_back(h),
            _ => {}
        }
    }

    pub(crate) fn release(&mut self, source: Source) {
        let ended = self.held.as_ref().is_some_and(|h| h.source == source && (!h.key || h.up));
        if ended {
            self.held = None;
        }
        for h in self.held.iter_mut().chain(self.queue.iter_mut()).filter(|h| h.source == source) {
            h.released = true;
        }
        self.dirty = true;
    }

    /// Everything held or waiting counts as let go (the window lost the focus; the key-ups may never come).
    pub(crate) fn release_all(&mut self) {
        let ended = self.held.as_ref().is_some_and(|h| !h.key || h.up);
        if ended {
            self.held = None;
        }
        self.queue.clear();
        if let Some(h) = &mut self.held {
            h.released = true;
        }
        self.dirty = true;
    }

    /// A run of `ticks` that starts a fresh press and is longer than [`PRESS_TICKS`]: how many ticks to run with the key down.
    pub(crate) fn press_part(&self, ticks: u32) -> Option<u32> {
        let fresh = self.held.as_ref().is_some_and(|h| h.key && !h.up && h.down_ticks == 0);
        // a button still held in `HoldMode::Down` is down for the whole run
        let keep = self.hold_mode == HoldMode::Down && self.held.as_ref().is_some_and(|h| !h.released);
        (fresh && !keep && ticks > PRESS_TICKS).then_some(PRESS_TICKS)
    }

    /// The held key goes up in the firmware after one run of ticks with it down, however long the user holds the button (the
    /// firmware would repeat it by itself); a button held on goes down again as the monitor's slow auto-repeat does. In
    /// [`HoldMode::Down`] it stays down until the user lets go.
    pub(crate) fn release_due(&mut self) {
        let keep = self.hold_mode == HoldMode::Down;
        let due = |h: &&mut Held| h.key && !h.up && h.down_ticks >= MIN_PRESS_TICKS && (h.released || !keep);
        let Some(h) = self.held.as_mut().filter(due) else { return };
        let done = h.released;
        h.up = true;
        let note = (h.button, h.down_ticks);
        self.press_note = Some(format!(
            "press: button {} was down {} ticks in the firmware (limits: seen from 50, one step up to about 800), now up",
            self.controls.buttons.get(note.0).map_or("?", |b| b.label.as_str()),
            note.1
        ));
        if let Err(e) = self.sim.release() {
            self.fail(&e);
        }
        if done {
            self.held = None;
        }
        self.dirty = true;
    }

    /// What the last press did, once (`--debug-keys` prints it): the button and the ticks the firmware saw it down.
    pub fn take_press_note(&mut self) -> Option<String> {
        self.press_note.take()
    }

    /// One redraw of a button still held after the firmware saw it up: the slow auto-repeat.
    pub(crate) fn repeat_due(&mut self) {
        let Some(h) = self.held.as_mut().filter(|h| h.up && !h.released) else { return };
        h.frames += 1;
        if h.frames < REPEAT_DELAY || !(h.frames - REPEAT_DELAY).is_multiple_of(REPEAT_EVERY) {
            return;
        }
        h.up = false;
        h.down_ticks = 0;
        let name = self.controls.buttons.get(h.button).map(|b| b.target.clone());
        if let Some(Target::Key(n)) = name
            && let Err(e) = self.sim.press(&n)
        {
            self.fail(&e);
        }
    }
}
