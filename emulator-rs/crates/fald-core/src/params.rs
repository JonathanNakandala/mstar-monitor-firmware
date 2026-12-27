//! Settings of one run and the tables read from a firmware image (given, never embedded here).

/// Zones across.
pub const ZONES_X: usize = 24;
/// Zones down.
pub const ZONES_Y: usize = 16;
/// Panel width in pixels.
pub const SCREEN_W: usize = 3840;
/// Panel height in pixels.
pub const SCREEN_H: usize = 2160;
/// Zone width in pixels.
pub const ZONE_W: usize = SCREEN_W / ZONES_X;
/// Zone height in pixels.
pub const ZONE_H: usize = SCREEN_H / ZONES_Y;
/// Full-scale LED duty.
pub const PWM_FULL: i64 = 1600;
/// The brightness word of HDR mode.
pub const LEVEL_HDR: i64 = 0xFFFF;

/// A curve choice: a table number, or an explicit 256-entry table.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Curve {
    /// Index into the firmware's curve list (an empty slot is the identity).
    Index(usize),
    /// An explicit table of 256 entries.
    Table(Vec<i64>),
}

/// How zones are spread after the input curve.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Spatial {
    /// Weighted 5-tap blur (`2E:88` bit 6 set).
    Blur,
    /// Ring drops (bit 6 clear).
    Rings,
    /// No spreading.
    None,
}

/// Settings of one run; `Params::default()` is HDR backlight mode with Smart HDR Normal.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Params {
    /// `2E:3E`, 0 = block average .. 8 = block maximum.
    pub blend: i64,
    /// Input curve.
    pub input_curve: Curve,
    /// Output curve.
    pub output_curve: Curve,
    /// `2E:48,B0,B1,84,85`.
    pub weights: [i64; 5],
    /// Spatial stage.
    pub spatial: Spatial,
    /// `2E:87` (rise).
    pub up: i64,
    /// `2E:49` (fall).
    pub down: i64,
    /// `2E:AE`.
    pub low_th: i64,
    /// `2E:AF`.
    pub high_th: i64,
    /// `2E:88` bit 7: thresholds act per zone, not on the frame mean.
    pub per_zone: bool,
    /// `2E:52`, 0 = no limit.
    pub max_speed: i64,
    /// `2E:4A`, 0 = every zone full.
    pub strength: i64,
    /// `2E:86`.
    pub min_clamp: i64,
    /// `2E:4B`.
    pub global_strength: i64,
    /// Brightness word.
    pub level16: i64,
    /// Power budget (sum of duty).
    pub budget: i64,
    /// LD context `+0x11` equal to 0: every zone takes `global_strength`, whatever the picture.
    pub flat: bool,
}

impl Default for Params {
    fn default() -> Self {
        Self {
            blend: 0,
            input_curve: Curve::Index(0),
            output_curve: Curve::Index(2),
            weights: [92, 48, 34, 0, 0],
            spatial: Spatial::Blur,
            up: 246,
            down: 246,
            low_th: 20,
            high_th: 54,
            per_zone: false,
            max_speed: 0,
            strength: 255,
            min_clamp: 0,
            global_strength: 255,
            level16: LEVEL_HDR,
            budget: 190_080,
            flat: false,
        }
    }
}

/// The curve tables of an image: 16 slots each; `None` is the identity.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Firmware {
    /// Input curves.
    pub input_curves: Vec<Option<Vec<i64>>>,
    /// Output curves.
    pub output_curves: Vec<Option<Vec<i64>>>,
}

impl Firmware {
    /// The input table for `c`, `None` for the identity.
    #[must_use]
    pub fn input<'a>(&'a self, c: &'a Curve) -> Option<&'a [i64]> {
        Self::pick(&self.input_curves, c)
    }

    /// The output table for `c`, `None` for the identity.
    #[must_use]
    pub fn output<'a>(&'a self, c: &'a Curve) -> Option<&'a [i64]> {
        Self::pick(&self.output_curves, c)
    }

    fn pick<'a>(list: &'a [Option<Vec<i64>>], c: &'a Curve) -> Option<&'a [i64]> {
        match c {
            Curve::Index(i) => list.get(*i).and_then(|t| t.as_deref()),
            Curve::Table(t) => Some(t),
        }
    }
}
