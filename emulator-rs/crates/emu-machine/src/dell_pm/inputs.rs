//! What the 8051 sees of the four video inputs, so that a source can wake the monitor from standby. The program's wake
//! detector (`0x521F`) and its filter (`0x824F`) are the program's own; only the input registers are set here.
//!
//! Grades: [C] the program does this with the register (run in the model); [I] what the bit stands for is inferred;
//! model: a choice of this model. None of it was read from a monitor.
//!
//! | input | register.bit | what the program does with it | grade |
//! |---|---|---|---|
//! | DP, mDP | `0x11C2`, `0x12C2` bit 0 | wake cause `0x0A` with the input's index | [C]; "the source sends" [I] |
//! | HDMI 1, 2 | `0x386` bit 5, `0x38B` bit 0 | wake cause 2, then it checks before it stays awake | [C]; "event" [I] |
//! | HDMI 1, 2 | `0x3A2` bit 6, `0x3A1` bit 0 | without it the check fails | [C]; "cable 5 V" [I] |
//! | HDMI 1, 2 | `0x170264`, `0x170464` (`0x88` in each byte) | without it the check fails | [C]; "video" [I] |
//! | HDMI 1, 2 | `0x1712CC`, `0x1715CC` bit 1 | read by the same check (needed on HDMI 2) | [C]; "video" [I] |
//!
//! Model choices: an HDMI event bit is set for [`EVENT_STEPS`] steps whenever the source gains something (cable, then
//! video), also when video returns on a connected cable; levels are rewritten every step; `DisplayPort` and Mini
//! `DisplayPort` without video show nothing to the 8051. The check also has a clock-counter path, which is not modelled.

use super::{DellPm, DellSystem};
use emu_core::EmuResult;

/// Steps (about 1 ms each) an HDMI event bit stays set.
pub const EVENT_STEPS: u32 = 600;

/// A video input, in the order of the program's own table (code `0x2C39`): its index is the wake's second byte.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Input {
    /// `DisplayPort` (VCP `60` value `0F`).
    DisplayPort,
    /// Mini `DisplayPort` (`10`).
    MiniDisplayPort,
    /// HDMI 1 (`11`).
    Hdmi1,
    /// HDMI 2 (`12`).
    Hdmi2,
}

/// What a source on an input is doing.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub enum Link {
    /// Nothing connected.
    #[default]
    Unplugged,
    /// A cable and a source that sends no video (asleep).
    Cable,
    /// A source sending video.
    Video,
}

/// The state of the four inputs as set by [`DellSystem::connect`].
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct Inputs {
    links: [Option<Link>; 4],
    event_left: [u32; 4],
}

struct Pins {
    dp: Option<u16>,
    event: (u16, u8),
    cable: (u16, u8),
    video: u16,
    status: u16,
}

impl Input {
    fn pins(self) -> Pins {
        let dp = |at| Pins { dp: Some(at), event: (0, 0), cable: (0, 0), video: 0, status: 0 };
        let hdmi = |event, cable, video, status| Pins { dp: None, event, cable, video, status };
        match self {
            Self::DisplayPort => dp(0x11C2),
            Self::MiniDisplayPort => dp(0x12C2),
            Self::Hdmi1 => hdmi((0x386, 0x20), (0x3A2, 0x40), 0x0264, 0x12CC),
            Self::Hdmi2 => hdmi((0x38B, 0x01), (0x3A1, 0x01), 0x0464, 0x15CC),
        }
    }
}

fn put(pm: &DellPm, at: u16, mask: u8, on: bool) {
    let old = pm.get(at);
    pm.set(at, if on { old | mask } else { old & !mask });
}

impl Inputs {
    /// Records the new state; true if the source gained something.
    fn set(&mut self, input: Input, link: Link) -> bool {
        let i = input as usize;
        let (Some(slot), Some(left)) = (self.links.get_mut(i), self.event_left.get_mut(i)) else { return false };
        let gained = link > slot.unwrap_or_default();
        *slot = Some(link);
        *left = if gained { EVENT_STEPS } else { 0 };
        gained
    }

    /// Writes the levels of every input that was ever set, and ends events that have run their time.
    pub(crate) fn drive(&mut self, pm: &DellPm) {
        let all = [Input::DisplayPort, Input::MiniDisplayPort, Input::Hdmi1, Input::Hdmi2];
        for (input, (link, left)) in all.into_iter().zip(self.links.iter().zip(&mut self.event_left)) {
            let Some(link) = *link else { continue };
            let pins = input.pins();
            if let Some(at) = pins.dp {
                put(pm, at, 0x01, link == Link::Video);
                continue;
            }
            put(pm, pins.event.0, pins.event.1, *left > 0);
            put(pm, pins.cable.0, pins.cable.1, link >= Link::Cable);
            put(pm, pins.video, 0x88, link == Link::Video);
            put(pm, pins.video + 1, 0x88, link == Link::Video);
            put(pm, pins.status, 0x02, link == Link::Video);
            *left = left.saturating_sub(1);
        }
    }
}

impl DellSystem {
    /// What the source on `input` is doing from now on. The 8051 sees it on all four inputs; the application gets the
    /// picture only on Mini `DisplayPort`, which is the board's port `dp1` (its `source_plug_dp1` events: with them
    /// alone the application selects input 1 [C]). The other inputs need a source of their own on the application, so
    /// after a wake on them the application finds no signal there, scans, and goes back to standby.
    ///
    /// # Errors
    /// A board without those events.
    pub fn connect(&mut self, input: Input, link: Link) -> EmuResult<()> {
        self.inputs.set(input, link);
        if let Some(pm) = self.machine.dell_pm() {
            self.inputs.drive(pm);
        }
        if input == Input::MiniDisplayPort { self.application_source(link == Link::Video) } else { Ok(()) }
    }
}
