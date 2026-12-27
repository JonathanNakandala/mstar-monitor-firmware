//! One primitive of the log onto a buffer.

use super::text::{self, TextStyle};
use super::{BITMAP, Canvas, FILL, RECT, TEXT_DYNAMIC, TEXT_STATIC, plane, q555};
use crate::log::Draw;
use crate::res::Resources;
use emu_devices::ge::gradient::{Direction, Ramp, halves};

fn u32le(b: &[u8], at: usize) -> Option<u32> {
    Some(u32::from_le_bytes(b.get(at..at + 4)?.try_into().ok()?))
}

/// What became of a primitive.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Painted {
    /// Left out: transparent, unknown, or something is missing.
    No,
    Yes,
    /// Yes, with a colour gradient (approximate).
    Gradient,
}

impl From<bool> for Painted {
    fn from(on: bool) -> Self {
        if on { Self::Yes } else { Self::No }
    }
}

/// A rectangle in the colours `from` and `to` (ARGB at 0 and 4) with the style word at 8: a gradient for the styles that
/// name a direction, else plain `from`. The styles are read from the Dell's program [C]; other firmware built from the same
/// parts is taken to use the same numbers [I]. A record cut short in a trimmed log is a plain fill.
fn block(cv: &mut Canvas, rec: &[u8], r: (i32, i32, i32, i32), clip: (i32, i32, i32, i32)) -> Painted {
    let Some(from) = u32le(rec, 0).filter(|v| v >> 24 != 0) else { return Painted::No };
    let gradient = u32le(rec, 4).filter(|to| *to != from).zip(u32le(rec, 8).and_then(Direction::of_style));
    let Some((to, direction)) = gradient else {
        cv.fill(r, [q555(from >> 16), q555(from >> 8), q555(from)], clip);
        return Painted::Yes;
    };
    for (part, a, b) in halves(r, from, to, direction) {
        cv.ramp(part, &Ramp::between(a, b, (part.2, part.3), direction), clip);
    }
    Painted::Gradient
}

/// True for a level bar part the program draws with round corners, which no renderer here does.
fn round(rec: &[u8]) -> bool {
    u32le(rec, 0x10) == Some(1) && rec.get(0x15).is_some_and(|v| *v != 0)
}

/// Paints one primitive on `cv` with its rectangle `r` (the log's, or shifted into a window's surface). `tiled`: a picture
/// is repeated over its rectangle with its alpha (the Samsung), not stretched.
pub(super) fn paint(
    cv: &mut Canvas,
    res: &Resources,
    lang: usize,
    d: &Draw,
    r: (i32, i32, i32, i32),
    tiled: bool,
) -> Painted {
    let clip = (r.0, r.1, r.0 + r.2, r.1 + r.3);
    match d.kind {
        FILL => block(cv, &d.rec, r, clip),
        // Two colours need the whole record: without its style word it is not known which of the two shows.
        RECT => match d.rec.get(..8) {
            Some(c) if c[..4] == c[4..] || d.rec.len() >= 24 && !round(&d.rec) => block(cv, &d.rec, r, clip),
            _ => Painted::No,
        },
        BITMAP => d
            .rec
            .get(..2)
            .map(|b| usize::from(u16::from_le_bytes([b[0], b[1]])))
            .and_then(|i| res.bitmaps.rgba(i))
            .is_some_and(|bm| {
                if tiled {
                    plane::tile(cv, &bm, r);
                } else {
                    cv.blit(&bm.px, bm.w, bm.h, r, clip);
                }
                true
            })
            .into(),
        TEXT_DYNAMIC => d
            .text
            .as_deref()
            .zip(d.rec.get(..16))
            .is_some_and(|(t, rec)| {
                let st = TextStyle {
                    font: u32::from(rec[0]),
                    colour: u32le(rec, 8).unwrap_or(0),
                    attrib: rec[12],
                    flag: rec[13],
                    dis: rec[14],
                };
                text::draw_text(cv, res, t, lang, r, &st);
                true
            })
            .into(),
        TEXT_STATIC => d
            .rec
            .get(..12)
            .is_some_and(|rec| {
                let id = usize::from(u16::from_le_bytes([rec[2], rec[3]]));
                let Some(t) = res.strings.text(lang, id) else { return false };
                let st = TextStyle {
                    font: u32::from(rec[0]),
                    colour: u32le(rec, 4).unwrap_or(0),
                    attrib: rec[8],
                    flag: rec[9],
                    dis: rec[10],
                };
                text::draw_text(cv, res, &t, lang, r, &st);
                true
            })
            .into(),
        _ => Painted::No,
    }
}
