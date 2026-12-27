//! One declared display mode, and the set of distinct modes of an EDID.

/// A mode as one place of an EDID declares it.
#[derive(Clone, Debug, PartialEq)]
pub struct Mode {
    /// Active pixels.
    pub width: u32,
    /// Active lines of the frame.
    pub height: u32,
    /// Vertical rate in Hz (field rate when interlaced).
    pub refresh: f64,
    /// Interlaced.
    pub interlaced: bool,
    /// Where it was declared: `established`, `standard`, `detailed`, `cta-detailed`, `cta-vic`, `hdmi-vic`,
    /// `displayid`, `cta-420-only`.
    pub from: &'static str,
    /// The CTA-861 or HDMI video identification code.
    pub vic: Option<u32>,
    /// Pixel clock in kHz, for detailed timings.
    pub clock_khz: Option<u32>,
    /// `only` (no RGB or 4:4:4 form) or `also`.
    pub ycbcr420: Option<&'static str>,
}

impl Mode {
    /// A mode with no code, clock or 4:2:0 note.
    #[must_use]
    pub fn new(width: u32, height: u32, refresh: f64, from: &'static str) -> Self {
        Mode { width, height, refresh, interlaced: false, from, vic: None, clock_khz: None, ycbcr420: None }
    }

    /// A detailed timing from its active and total sizes; the rate is derived from the clock.
    #[must_use]
    pub fn detailed(
        active: (u32, u32),
        total: (u32, u32),
        clock_khz: u32,
        interlaced: bool,
        from: &'static str,
    ) -> Self {
        let frame = f64::from(total.0) * f64::from(total.1);
        let hz = if frame > 0.0 { f64::from(clock_khz) * 1000.0 / frame } else { 0.0 };
        let height = if interlaced { active.1 * 2 } else { active.1 };
        Mode {
            interlaced,
            clock_khz: Some(clock_khz),
            ..Mode::new(active.0, height, (hz * 100.0).round() / 100.0, from)
        }
    }

    /// Size and rounded rate: what a source's mode list shows.
    #[must_use]
    pub fn key(&self) -> Key {
        (self.width, self.height, self.interlaced, self.refresh.round() as u32)
    }
}

/// Width, height, interlaced, rounded rate.
pub type Key = (u32, u32, bool, u32);

/// A distinct mode, and whether it is declared as 4:2:0 only.
pub type Listed = (Key, bool);

/// `WxH[i]@R`.
#[must_use]
pub fn name(k: Key) -> String {
    format!("{}x{}{}@{}", k.0, k.1, if k.2 { "i" } else { "" }, k.3)
}

/// The distinct modes, largest first, each with whether every declaration of it is 4:2:0 only.
#[must_use]
pub fn distinct(modes: &[Mode]) -> Vec<Listed> {
    let mut out: Vec<Listed> = Vec::new();
    for m in modes {
        let only = m.ycbcr420 == Some("only");
        match out.iter_mut().find(|e| e.0 == m.key()) {
            Some(e) => e.1 &= only,
            None => out.push((m.key(), only)),
        }
    }
    out.sort_by(|a, b| {
        let area = |k: Key| (u64::from(k.0) * u64::from(k.1), k.0, !k.2, k.3);
        area(b.0).cmp(&area(a.0))
    });
    out
}

/// `3840x2160@60,30; 1920x1080@60` (`y` marks 4:2:0 only).
#[must_use]
pub fn compact(list: &[Listed]) -> String {
    let mut groups: Vec<(String, Vec<String>)> = Vec::new();
    for (k, only) in list {
        let size = format!("{}x{}{}", k.0, k.1, if k.2 { "i" } else { "" });
        let rate = format!("{}{}", k.3, if *only { "y" } else { "" });
        match groups.iter_mut().find(|g| g.0 == size) {
            Some(g) => g.1.push(rate),
            None => groups.push((size, vec![rate])),
        }
    }
    groups.iter().map(|(s, r)| format!("{s}@{}", r.join(","))).collect::<Vec<_>>().join("; ")
}
