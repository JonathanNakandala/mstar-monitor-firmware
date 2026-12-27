//! Parsing and checking a `signals` entry of an `emu.source/1` file.

use crate::error::{Result, err};
use crate::json::{boolean, object, only_keys, uint};
use crate::signal::{Audio, AudioKind, Colorimetry, Format, Hdr, Range, SignalState, Vrr, VrrKind};
use crate::timing::Timing;
use serde_json::{Map, Value};

const KEYS: [&str; 11] = [
    "timing",
    "format",
    "depth",
    "colorimetry",
    "range",
    "hdr",
    "vrr",
    "audio",
    "scrambling",
    "protected",
    "refresh_hz",
];

fn word<T>(
    o: &Map<String, Value>,
    key: &str,
    path: &str,
    parse: fn(&str) -> Option<T>,
    words: fn() -> String,
) -> Result<Option<T>> {
    let Some(v) = o.get(key) else { return Ok(None) };
    let p = format!("{path}.{key}");
    let s = v.as_str().ok_or_else(|| err(&p, "expected a string"))?;
    parse(s).map(Some).ok_or_else(|| err(&p, format!("{s:?} is not one of: {}", words())))
}

fn vrr(v: &Value, path: &str) -> Result<Vrr> {
    let none = Vrr { kind: VrrKind::None, min_hz: 0.0, max_hz: 0.0 };
    if let Some(s) = v.as_str() {
        let kind = VrrKind::parse(s).ok_or_else(|| err(path, format!("{s:?} is not one of: {}", VrrKind::words())))?;
        return if kind == VrrKind::None {
            Ok(none)
        } else {
            Err(err(path, "a VRR kind needs an object with min_hz and max_hz"))
        };
    }
    let o = object(v, path)?;
    only_keys(o, path, &["kind", "min_hz", "max_hz"])?;
    let kind = word(o, "kind", path, VrrKind::parse, VrrKind::words)?
        .ok_or_else(|| err(format!("{path}.kind"), "required"))?;
    let hz = |k: &str| o.get(k).and_then(Value::as_f64).ok_or_else(|| err(format!("{path}.{k}"), "expected a number"));
    let (min_hz, max_hz) = (hz("min_hz")?, hz("max_hz")?);
    if !(min_hz > 0.0 && min_hz <= max_hz) {
        return Err(err(path, format!("range {min_hz} to {max_hz} Hz: need 0 < min_hz <= max_hz")));
    }
    Ok(Vrr { kind, min_hz, max_hz })
}

pub(crate) fn audio(v: &Value, path: &str) -> Result<Audio> {
    let none = Audio { kind: AudioKind::None, channels: 0, rate_khz: 0 };
    if v.as_str() == Some("none") {
        return Ok(none);
    }
    let o = object(v, path)?;
    only_keys(o, path, &["kind", "channels", "rate_khz"])?;
    let kind = word(o, "kind", path, AudioKind::parse, AudioKind::words)?
        .ok_or_else(|| err(format!("{path}.kind"), "required"))?;
    if kind == AudioKind::None {
        return Ok(none);
    }
    let channels = u8::try_from(uint(o, "channels", path)?).ok().filter(|c| (2..=8).contains(c));
    let channels = channels.ok_or_else(|| err(format!("{path}.channels"), "2 to 8"))?;
    let rate_khz =
        u32::try_from(uint(o, "rate_khz", path)?).ok().filter(|r| [32, 44, 48, 88, 96, 176, 192].contains(r));
    let rate_khz = rate_khz.ok_or_else(|| err(format!("{path}.rate_khz"), "one of 32, 44, 48, 88, 96, 176, 192"))?;
    Ok(Audio { kind, channels, rate_khz })
}

impl SignalState {
    /// Parses one `signals` entry; the second value is the warnings (a refresh that disagrees with the totals, an HDR
    /// state at 8 bit).
    ///
    /// # Errors
    /// An unknown key, a bad value, or a combination the standards do not allow (4:2:2 above 12 bit, 4:2:0 at 6 bit, 6 bit
    /// outside RGB).
    pub fn from_value(v: &Value, path: &str) -> Result<(Self, Vec<String>)> {
        let o = object(v, path)?;
        only_keys(o, path, &KEYS)?;
        let t = o.get("timing").ok_or_else(|| err(format!("{path}.timing"), "required"))?;
        let mut s = Self::new(Timing::from_value(t, &format!("{path}.timing"))?);
        let mut warnings = Vec::new();
        if let Some(f) = word(o, "format", path, Format::parse, Format::words)? {
            s.format = f;
        }
        if let Some(d) = o.get("depth") {
            let depth = d.as_u64().and_then(|d| u8::try_from(d).ok()).filter(|d| [6, 8, 10, 12, 16].contains(d));
            s.depth = depth.ok_or_else(|| err(format!("{path}.depth"), "one of 6, 8, 10, 12, 16"))?;
        }
        s.colorimetry = word(o, "colorimetry", path, Colorimetry::parse, Colorimetry::words)?.unwrap_or(s.colorimetry);
        s.range = word(o, "range", path, Range::parse, Range::words)?.unwrap_or(s.range);
        s.hdr = word(o, "hdr", path, Hdr::parse, Hdr::words)?.unwrap_or(s.hdr);
        if let Some(v) = o.get("vrr") {
            s.vrr = vrr(v, &format!("{path}.vrr"))?;
        }
        if let Some(v) = o.get("audio") {
            s.audio = audio(v, &format!("{path}.audio"))?;
        }
        s.scrambling = boolean(o, "scrambling", path, false)?;
        s.protected = boolean(o, "protected", path, false)?;
        s.check(path)?;
        if let Some(r) = o.get("refresh_hz") {
            let want = r
                .as_f64()
                .filter(|r| *r > 0.0)
                .ok_or_else(|| err(format!("{path}.refresh_hz"), "expected a positive number"))?;
            let got = s.timing.refresh_hz();
            if (want - got).abs() / got > 0.005 {
                warnings.push(format!(
                    "{path}.refresh_hz: {want} Hz differs from the {got:.3} Hz the totals give by more than 0.5 %"
                ));
            }
        }
        if s.hdr != Hdr::None && s.depth < 10 {
            warnings.push(format!(
                "{path}.hdr: {} at {} bit is unusual (10 bit or more expected)",
                s.hdr.word(),
                s.depth
            ));
        }
        Ok((s, warnings))
    }

    /// Checks the combination of fields.
    ///
    /// # Errors
    /// 4:2:2 above 12 bit, 4:2:0 at 6 bit, 6 bit with a non-RGB format, a VRR range above the timing's refresh.
    pub fn check(&self, path: &str) -> Result<()> {
        let bad = |m: &str| Err(err(path, m));
        if self.depth == 6 && self.format != Format::Rgb {
            return bad("6 bit is an RGB depth only");
        }
        if self.format == Format::Ycbcr422 && self.depth > 12 {
            return bad("YCbCr 4:2:2 is limited to 12 bit");
        }
        if self.vrr.kind != VrrKind::None && self.vrr.max_hz + 0.5 < self.timing.refresh_hz() {
            return bad("the VRR range tops out below the timing's refresh");
        }
        Ok(())
    }
}
