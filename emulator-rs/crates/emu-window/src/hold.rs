//! The held button: what holds it down and what the firmware has seen of it.

use crate::input::Key;

/// Keys waiting behind the held one.
pub(crate) const QUEUE: usize = 8;

/// Redraws a button must stay down before the monitor's slow auto-repeat starts (about half a second at 60 a second).
pub(crate) const REPEAT_DELAY: u32 = 30;
/// Redraws between repeats once it has started (about 7 a second).
pub(crate) const REPEAT_EVERY: u32 = 8;

/// Ticks a key is down in the firmware: measured on the stock Dell dump, a press of 1 to 20 ticks is not seen, 50 to about
/// 800 ticks is one step and every further 1000 ticks or so adds one more (the firmware's own repeat). So a redraw longer than
/// this runs the first part with the key down and the rest with it up (a 2x speed or a long `--ticks-per-frame` moved the
/// menu two items a press).
pub(crate) const PRESS_TICKS: u32 = 300;
/// Fewest ticks a key stays down before it can be let go (shorter presses are not seen by the firmware).
pub(crate) const MIN_PRESS_TICKS: u32 = 100;

/// What a button held on does.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) enum HoldMode {
    /// One press, then the slow auto-repeat (the Dell's firmware would otherwise repeat too fast).
    #[default]
    Repeat,
    /// Down in the firmware as long as the user holds it (the Samsung acts on how long).
    Down,
}

/// What holds the pressed button down.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Source {
    Keyboard(Key),
    Mouse,
}

#[derive(Clone, Copy, Debug)]
pub(crate) struct Held {
    pub(crate) source: Source,
    pub(crate) button: usize,
    /// A held key (released with `key_release_all`), as opposed to a one-shot event.
    pub(crate) key: bool,
    /// Ticks the firmware has run with it down.
    pub(crate) down_ticks: u32,
    /// The user let go (the release waits for one tick of the key being down).
    pub(crate) released: bool,
    /// The firmware has seen the key go up while the user still holds the button: a long hold is one press, not one per redraw
    /// (the firmware repeats a held key by itself, one step per few hundred ticks, which at 500 ticks a redraw moved the
    /// menu once per redraw).
    pub(crate) up: bool,
    /// Redraws the user has held it.
    pub(crate) frames: u32,
}
