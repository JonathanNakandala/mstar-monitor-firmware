//! A video timing: by name (`cta:97`, `dmt:0x52`) or explicit, with the refresh derived from the totals.

use crate::error::{Result, err};
use crate::json::{number_of, object, only_keys};
use crate::timing_table::{cta, dmt};
use serde_json::{Map, Value};

/// A timing. The refresh is derived (`pixel_clock / (htotal x vtotal)`), never stored.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Timing {
    /// Name for reports (`cta:97 2160p60`, or `explicit`).
    pub name: String,
    /// Active width.
    pub hactive: u32,
    /// Horizontal front porch.
    pub hfront: u32,
    /// Horizontal sync width.
    pub hsync: u32,
    /// Horizontal total.
    pub htotal: u32,
    /// Active height.
    pub vactive: u32,
    /// Vertical front porch.
    pub vfront: u32,
    /// Vertical sync width.
    pub vsync: u32,
    /// Vertical total (a whole frame for interlaced).
    pub vtotal: u32,
    /// Pixel clock in kHz.
    pub pixel_clock_khz: u32,
    /// Interlaced (the refresh derived is then the frame rate).
    pub interlaced: bool,
    /// Positive horizontal sync.
    pub hsync_positive: bool,
    /// Positive vertical sync.
    pub vsync_positive: bool,
}

impl Timing {
    /// Frame refresh derived from the totals.
    #[must_use]
    pub fn refresh_hz(&self) -> f64 {
        let frame = f64::from(self.htotal) * f64::from(self.vtotal);
        if frame == 0.0 { 0.0 } else { f64::from(self.pixel_clock_khz) * 1000.0 / frame }
    }

    /// Pixel clock in the 10 kHz units the firmware uses.
    #[must_use]
    pub fn pixel_clock_10khz(&self) -> u32 {
        self.pixel_clock_khz / 10
    }

    /// A table timing from `cta:<VIC>` or `dmt:<id>` (decimal or `0x`).
    ///
    /// # Errors
    /// The text is not that form, or the number is not in the table (the error lists the table).
    pub fn named(text: &str, path: &str) -> Result<Self> {
        let (kind, id) = text.split_once(':').ok_or_else(|| err(path, "expected \"cta:<VIC>\" or \"dmt:<id>\""))?;
        let n = number_of(&Value::String(id.to_owned())).and_then(|n| u32::try_from(n).ok());
        let n = n.ok_or_else(|| err(path, format!("{id:?} is not a number")))?;
        let found = match kind {
            "cta" => cta(n),
            "dmt" => dmt(n),
            _ => return Err(err(path, format!("unknown table {kind:?} (cta or dmt)"))),
        };
        found.ok_or_else(|| {
            let known = if kind == "cta" { crate::cta_vics() } else { crate::dmt_ids() };
            err(path, format!("{kind}:{n:#x} is not in the {kind} table (known: {known:?})"))
        })
    }

    /// An explicit timing object.
    ///
    /// # Errors
    /// Unknown key, missing number, totals smaller than the active size, porches that do not fit.
    pub fn explicit(o: &Map<String, Value>, path: &str) -> Result<Self> {
        const KEYS: [&str; 12] = [
            "hactive",
            "vactive",
            "htotal",
            "vtotal",
            "pixel_clock_khz",
            "hfront",
            "hsync",
            "vfront",
            "vsync",
            "interlaced",
            "hsync_pol",
            "vsync_pol",
        ];
        only_keys(o, path, &KEYS)?;
        let num = |k: &str, default: Option<u32>| -> Result<u32> {
            match o.get(k).map(number_of) {
                Some(Some(n)) => u32::try_from(n).map_err(|_| err(format!("{path}.{k}"), "too large")),
                Some(None) => Err(err(format!("{path}.{k}"), "expected a non-negative integer")),
                None => default.ok_or_else(|| err(format!("{path}.{k}"), "required in an explicit timing")),
            }
        };
        let pol = |k: &str| -> Result<bool> {
            match o.get(k).and_then(Value::as_str) {
                None if !o.contains_key(k) => Ok(true),
                Some("pos") => Ok(true),
                Some("neg") => Ok(false),
                _ => Err(err(format!("{path}.{k}"), "expected \"pos\" or \"neg\"")),
            }
        };
        let (hactive, vactive) = (num("hactive", None)?, num("vactive", None)?);
        let (htotal, vtotal) = (num("htotal", None)?, num("vtotal", None)?);
        let hblank = htotal.saturating_sub(hactive);
        let vblank = vtotal.saturating_sub(vactive);
        let t = Self {
            name: "explicit".to_owned(),
            hactive,
            vactive,
            htotal,
            vtotal,
            pixel_clock_khz: num("pixel_clock_khz", None)?,
            hfront: num("hfront", Some(hblank / 4))?,
            hsync: num("hsync", Some(hblank / 4))?,
            vfront: num("vfront", Some(vblank / 4))?,
            vsync: num("vsync", Some(vblank / 4))?,
            interlaced: crate::json::boolean(o, "interlaced", path, false)?,
            hsync_positive: pol("hsync_pol")?,
            vsync_positive: pol("vsync_pol")?,
        };
        t.check(path)?;
        Ok(t)
    }

    /// Parses the `timing` field: a table name string or an explicit object.
    ///
    /// # Errors
    /// See [`Timing::named`] and [`Timing::explicit`].
    pub fn from_value(v: &Value, path: &str) -> Result<Self> {
        match v {
            Value::String(s) => Self::named(s, path),
            Value::Object(_) => Self::explicit(object(v, path)?, path),
            _ => Err(err(path, "expected \"cta:<VIC>\", \"dmt:<id>\" or an object")),
        }
    }

    /// Checks the numbers against each other.
    ///
    /// # Errors
    /// Zero sizes, totals below the active size, porch plus sync wider than the blanking, a clock outside 1 MHz to 1.2 GHz.
    pub fn check(&self, path: &str) -> Result<()> {
        let bad = |m: String| Err(err(path, m));
        if self.hactive == 0 || self.vactive == 0 {
            return bad("active size is zero".to_owned());
        }
        if self.htotal < self.hactive || self.vtotal < self.vactive {
            return bad(format!(
                "total {}x{} is smaller than active {}x{}",
                self.htotal, self.vtotal, self.hactive, self.vactive
            ));
        }
        if self.hfront + self.hsync > self.htotal - self.hactive
            || self.vfront + self.vsync > self.vtotal - self.vactive
        {
            return bad("front porch plus sync is wider than the blanking".to_owned());
        }
        if !(1_000..=1_200_000).contains(&self.pixel_clock_khz) {
            return bad(format!("pixel clock {} kHz is outside 1000 to 1200000", self.pixel_clock_khz));
        }
        Ok(())
    }
}
