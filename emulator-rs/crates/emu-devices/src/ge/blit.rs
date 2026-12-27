//! Drawing one command into DRAM: rectangle fill (plain or with a gradient) and bit blit, with clip, stretch, source colour key and the alpha
//! blend modes the firmware uses. A command with a feature the model lacks draws nothing and says why.

// x, y, w, h, a, r, g, b and the like are the domain's own names.
#![allow(clippy::many_single_char_names)]

use super::Regs;
use super::gradient::{self, Ramp};
use super::pixel::{self, Surface};
use emu_bus::Ram;
use emu_core::EmuResult;

/// Largest rectangle one command may cover (a guard against garbage registers).
const MAX_SIDE: i32 = 8192;

#[derive(Default)]
pub(super) struct Outcome {
    pub(super) skipped: Option<&'static str>,
    pub(super) pixels: u32,
}

fn skip(why: &'static str) -> Outcome {
    Outcome { skipped: Some(why), pixels: 0 }
}

/// What applies to every pixel of a command.
struct Pipe<'a> {
    enables: u32,
    blend: u32,
    alpha_from: u32,
    const_alpha: u32,
    key_low: [u32; 3],
    key_high: [u32; 3],
    key_not: bool,
    dst: Surface,
    clut: &'a [u32; 256],
    regs: &'a Regs,
    nearest: bool,
}

fn rgb(c: u32) -> [u32; 3] {
    [c >> 16 & 255, c >> 8 & 255, c & 255]
}

impl Pipe<'_> {
    /// The colour of a source pixel of a palette or direct format.
    fn colour(&self, fmt: u32, v: u32) -> u32 {
        match fmt {
            // Font blits: the 16 colours in registers 0x35 to 0x54.
            pixel::I1 | pixel::I2 | pixel::I4 => self.regs.pair(0x35 + 2 * (v & 15) as usize),
            pixel::I8 => self.clut.get((v & 255) as usize).copied().unwrap_or(0),
            _ => pixel::expand(fmt, v),
        }
    }

    fn keyed(&self, c: u32) -> bool {
        if self.enables & 0x40 == 0 {
            return false;
        }
        let inside = rgb(c).iter().zip(self.key_low.iter().zip(&self.key_high)).all(|(v, (l, h))| v >= l && v <= h);
        inside != self.key_not
    }

    /// Writes the source colour `c` at (x, y) through key and blend. Returns whether a pixel was stored.
    fn put(&self, ram: &mut Ram, x: u32, y: u32, c: u32) -> EmuResult<bool> {
        if self.keyed(c) {
            return Ok(false);
        }
        let src_a = c >> 24;
        let blend = self.enables & 4 != 0;
        let dst =
            if blend || self.alpha_from == 2 { pixel::expand(self.dst.fmt, self.dst.load(ram, x, y)?) } else { 0 };
        let mut out = c;
        if blend {
            let k = match self.blend {
                0 => 255,
                1 => self.const_alpha,
                2 => src_a,
                _ => dst >> 24,
            };
            let mix = |s: u32, d: u32| (s * k + d * (255 - k) + 127) / 255;
            let ([sr, sg, sb], [dr, dg, db]) = (rgb(c), rgb(dst));
            out = mix(sr, dr) << 16 | mix(sg, dg) << 8 | mix(sb, db);
        } else {
            out &= 0x00ff_ffff;
        }
        let a = match self.alpha_from {
            0 => self.const_alpha,
            1 => src_a,
            _ => dst >> 24,
        };
        self.dst.store(ram, x, y, pixel::pack(self.dst.fmt, out & 0x00ff_ffff | a << 24))?;
        Ok(true)
    }
}

/// Inclusive destination rectangle of the command after the clip window.
pub(super) fn clipped(regs: &Regs) -> (i32, i32, i32, i32) {
    let (x0, y0, x1, y1) = (regs.s(0x68), regs.s(0x69), regs.s(0x6A), regs.s(0x6B));
    (
        x0.max(regs.s(0x55)).max(0),
        y0.max(regs.s(0x57)).max(0),
        x1.min(regs.s(0x56)).min(MAX_SIDE),
        y1.min(regs.s(0x58)).min(MAX_SIDE),
    )
}

/// Signed s1.12 initial phase of a stretch blit.
fn phase(v: u32) -> i32 {
    ((v & 0x1fff) << 19) as i32 >> 19
}

fn fill(ram: &mut Ram, p: &Pipe<'_>) -> EmuResult<Outcome> {
    let regs = p.regs;
    let ramp = gradient::is_gradient(regs.r(0x60)).then(|| Ramp::of(regs));
    if ramp.is_some() && p.dst.fmt == pixel::I8 {
        return Ok(skip("gradient to I8"));
    }
    let plain = regs.pair(0x70);
    let (left, top) = (regs.s(0x68), regs.s(0x69));
    let (x0, y0, x1, y1) = clipped(regs);
    let mut n = 0;
    for y in y0..=y1 {
        for x in x0..=x1 {
            let colour = ramp.map_or(plain, |r| r.at(x - left, y - top));
            if p.dst.fmt == pixel::I8 {
                p.dst.store(ram, x as u32, y as u32, colour & 255)?;
                n += 1;
            } else {
                n += u32::from(p.put(ram, x as u32, y as u32, colour)?);
            }
        }
    }
    Ok(Outcome { skipped: None, pixels: n })
}

fn blit(ram: &mut Ram, p: &Pipe<'_>, src: Surface) -> EmuResult<Outcome> {
    let regs = p.regs;
    let (w, h) = (regs.s(0x6E), regs.s(0x6F));
    if w <= 0 || h <= 0 || w > MAX_SIDE || h > MAX_SIDE {
        return Ok(skip("source size"));
    }
    let index_copy = src.fmt == pixel::I8 && p.dst.fmt == pixel::I8;
    if p.dst.fmt == pixel::I8 && !index_copy {
        return Ok(skip("conversion to I8"));
    }
    let stretch = regs.r(0x01) & 0x10 != 0;
    let step = |v: u32| if stretch { v as i32 } else { 0x1000 };
    let (dx, dy) = (step(regs.r(0x64)), step(regs.r(0x65)));
    let (px, py) = if stretch { (phase(regs.r(0x5E)), phase(regs.r(0x5F))) } else { (0, 0) };
    let smooth = !p.nearest && regs.r(0x60) & 0x4000 == 0 && !index_copy && (dx != 0x1000 || dy != 0x1000);
    let (sx, sy) = (regs.s(0x6C), regs.s(0x6D));
    let (left, top) = (regs.s(0x68), regs.s(0x69));
    let (x0, y0, x1, y1) = clipped(regs);
    let mut n = 0;
    for y in y0..=y1 {
        let v = i64::from(py) + i64::from(y - top) * i64::from(dy);
        for x in x0..=x1 {
            let u = i64::from(px) + i64::from(x - left) * i64::from(dx);
            // A source texel, held inside the source rectangle.
            let mut texel = |i: i64, j: i64| -> EmuResult<u32> {
                let i = sx + i.clamp(0, i64::from(w - 1)) as i32;
                let j = sy + j.clamp(0, i64::from(h - 1)) as i32;
                src.load(ram, i.max(0) as u32, j.max(0) as u32)
            };
            if index_copy {
                let t = texel((u + 0x800) >> 12, (v + 0x800) >> 12)?;
                p.dst.store(ram, x as u32, y as u32, t)?;
                n += 1;
                continue;
            }
            let near = p.colour(src.fmt, texel((u + 0x800) >> 12, (v + 0x800) >> 12)?);
            let c = if smooth {
                let (i, j) = (u >> 12, v >> 12);
                let (fx, fy) = ((u & 0xfff) as u64, (v & 0xfff) as u64);
                let taps = [
                    (p.colour(src.fmt, texel(i, j)?), (0x1000 - fx) * (0x1000 - fy)),
                    (p.colour(src.fmt, texel(i + 1, j)?), fx * (0x1000 - fy)),
                    (p.colour(src.fmt, texel(i, j + 1)?), (0x1000 - fx) * fy),
                    (p.colour(src.fmt, texel(i + 1, j + 1)?), fx * fy),
                ];
                if taps.iter().any(|&(c, weight)| weight != 0 && p.keyed(c)) { near } else { mean(&taps) }
            } else {
                near
            };
            n += u32::from(p.put(ram, x as u32, y as u32, c)?);
        }
    }
    Ok(Outcome { skipped: None, pixels: n })
}

/// The weighted mean of four colours; the weights sum to 2^24.
fn mean(taps: &[(u32, u64); 4]) -> u32 {
    (0..4).fold(0, |out, k| {
        let shift = 8 * k;
        let sum: u64 = taps.iter().map(|&(c, w)| u64::from(c >> shift & 255) * w).sum();
        out | (((sum + (1 << 23)) >> 24) as u32) << shift
    })
}

pub(super) fn run(ram: &mut Ram, regs: &Regs, clut: &[u32; 256], nearest: bool) -> EmuResult<Outcome> {
    let enables = regs.r(0x00);
    if enables & 1 == 0 {
        return Ok(skip("engine off"));
    }
    if enables & 0x20 != 0 {
        return Ok(skip("ROP2"));
    }
    if enables & 0x80 != 0 {
        return Ok(skip("destination colour key"));
    }
    if regs.r(0x60) & 0x0780 != 0 || regs.r(0x59) & 3 != 0 {
        return Ok(skip("direction or rotation"));
    }
    let fmt = regs.r(0x34);
    let dst = Surface { base: regs.pair(0x26), pitch: regs.r(0x33), fmt: fmt >> 8 & 0x1f };
    if pixel::bits(dst.fmt).is_none_or(|b| b < 8) {
        return Ok(skip("destination format"));
    }
    let blend = regs.r(0x11) & 15;
    if enables & 4 != 0 && blend > 3 {
        return Ok(skip("blend mode"));
    }
    let (high, low) = (rgb(regs.pair(0x14)), rgb(regs.pair(0x16)));
    let pipe = Pipe {
        enables,
        blend,
        alpha_from: regs.r(0x12) >> 8 & 0x1f,
        const_alpha: regs.r(0x13) & 255,
        key_low: low,
        key_high: high,
        key_not: regs.r(0x1C) & 1 != 0,
        dst,
        clut,
        regs,
        nearest,
    };
    match regs.r(0x60) >> 4 & 7 {
        3 => fill(ram, &pipe),
        4 => {
            let src = Surface { base: regs.pair(0x20), pitch: regs.r(0x30), fmt: fmt & 0x1f };
            if pixel::bits(src.fmt).is_none() {
                return Ok(skip("source format"));
            }
            blit(ram, &pipe, src)
        }
        _ => Ok(skip("primitive")),
    }
}
