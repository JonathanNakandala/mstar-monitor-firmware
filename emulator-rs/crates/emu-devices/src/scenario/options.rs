//! Choices that are not in the spec: which receiver, when the timeline steps, how often a source repeats its packets.

/// Run-time options of a scenario. Every value here is a model choice [U], not a measurement.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Options {
    /// HDMI receiver (0 = HDMI 1, 1 = HDMI 2).
    pub rx: u32,
    /// Ticks at which the steps of a `then` row happen (unplug, replug).
    pub phase_ticks: Vec<u32>,
    /// Tick at which a source switch row plugs the HDMI source in and drops the DisplayPort overlay.
    pub switch_at: u32,
    /// Flag latches are armed again every this many ticks (a source repeats its InfoFrames every frame, spec `timing_model`:
    /// 17); `None` arms them once.
    pub rearm_ticks: Option<u32>,
    /// With `rearm_ticks`, the event latches are re-armed as well (an experiment: a stable source raises its events once).
    pub rearm_events: bool,
    /// The event word `0x170264` is a level (reads `0x8888` while the source is present, acknowledges ignored)
    /// proposes, instead of the spec's one-shot; `false` restores the one-shot.
    pub level_event: bool,
    /// Pixels per capture clock for the HDMI capture rows; `None` takes the spec's HDMI rule (2 with the 1/40 ratio flag, else 1).
    pub pixel_factor: Option<u32>,
    /// The base row an overlay, timeline or switch row is put on when none is selected.
    pub default_base: String,
    /// Ticks per half period of a varying register (the FreeSync vtotal).
    pub varying_half_period: u32,
    /// Lines the varying vtotal moves by (the firmware's watcher tolerates 4).
    pub varying_delta: u16,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            rx: 0,
            phase_ticks: vec![8000, 12_000],
            switch_at: 12_000,
            rearm_ticks: Some(17),
            rearm_events: false,
            level_event: true,
            pixel_factor: None,
            default_base: "hdmi_1080p60_rgb".to_owned(),
            varying_half_period: 20,
            varying_delta: 2,
        }
    }
}
