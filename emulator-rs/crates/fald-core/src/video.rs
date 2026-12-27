//! `video.py` scene generators: harder moving scenes as pictures (statistics and optics are elsewhere).
//! Not ported: `VFrame.linear` (the 768x432 light picture belongs to the optics crate).

use crate::frame::Frame;
use crate::params::{SCREEN_H, SCREEN_W};
use crate::patterns::{CX, CY, blank, boxed, subtitle};
use crate::rng::Rng;
use crate::scene::Scene;

/// Names of the ported scenes (`video.SCENES`).
pub const NAMES: [&str; 9] =
    ["highlight", "starfield", "subtitles", "game_hud", "fades", "cuts", "desktop", "bright_day", "blink"];

const W: i64 = SCREEN_W as i64;
const H: i64 = SCREEN_H as i64;

/// A smooth, slowly panning dim background (`_backdrop`).
fn backdrop(shift: i64, low: i64, high: i64) -> Frame {
    let (cols, rows) = (SCREEN_W / 8, SCREEN_H / 8);
    let xs: Vec<f64> = (0..cols).map(|c| ((c * 8) as i64 + shift) as f64 / 700.0).collect();
    let ys: Vec<f64> = (0..rows).map(|r| (r * 8) as f64 / 500.0).collect();
    let mut f = blank(0);
    for (r, y) in ys.iter().enumerate() {
        for (c, x) in xs.iter().enumerate() {
            let wave = 0.5 + 0.25 * (x + 2.0 * y.sin()).sin() + 0.25 * (1.7 * x - y).cos();
            let v = (low as f64 + (high - low) as f64 * wave) as u8;
            f.fill((c * 8) as i64, (c * 8 + 8) as i64, (r * 8) as i64, (r * 8 + 8) as i64, v);
        }
    }
    f
}

fn highlight() -> Scene {
    let frame = |i: usize| {
        let mut f = blank(10);
        f.rect(500 + 24 * i as i64, 500 + 11 * i as i64, 60, 60, 255);
        f
    };
    Scene::bare(90, Box::new(frame))
}

fn starfield() -> Scene {
    let mut rng = Rng::new(7);
    let xs = rng.integers_vec(0, W, 160);
    let ys = rng.integers_vec(0, H - 8, 160);
    let sizes = rng.choice(&[4, 6, 8, 16], 160, &[0.5, 0.25, 0.2, 0.05]);
    let vals = rng.integers_vec(150, 256, 160);
    let frame = move |i: usize| {
        let mut f = blank(0);
        for (((&x, &y), &s), &v) in xs.iter().zip(&ys).zip(&sizes).zip(&vals) {
            f.rect((x + 4 * i as i64) % (W - 16), y, s, s, v as u8);
        }
        f
    };
    Scene::bare(80, Box::new(frame))
}

fn subtitles() -> Scene {
    let text = subtitle(255, 0);
    let frame = move |i: usize| {
        let mut f = backdrop(6 * i as i64, 8, 48);
        if (i / 30) % 2 == 1 {
            f.overlay(&text, 235);
        }
        f
    };
    Scene::bare(120, Box::new(frame))
}

fn game_hud() -> Scene {
    let frame = |i: usize| {
        let mut f = backdrop(14 * i as i64, 6, 90);
        f.rect(160, 1940, 700, 50, 220); // health bar
        f.rect(160, 2020, 500, 30, 140);
        f.rect(3300, 120, 420, 420, 60); // minimap
        f.rect(3440, 260, 30, 30, 255);
        f.rect(3600, 1960, 40, 90, 255); // ammo digits
        f.rect(3660, 1960, 40, 90, 255);
        f.rect(W / 2 - 30, H / 2 - 3, 60, 6, 255); // crosshair
        f.rect(W / 2 - 3, H / 2 - 30, 6, 60, 255);
        if matches!(i, 30 | 31 | 38 | 39) {
            f.rect(2100, 1400, 300, 220, 255);
        }
        if (70..100).contains(&i) {
            let side = 900 - 12 * (i as i64 - 70);
            f.rect(1200 - side / 2, 900 - side / 2, side, side, (255 - 6 * (i as i64 - 70)) as u8);
        }
        f
    };
    Scene::bare(120, Box::new(frame))
}

fn fades() -> Scene {
    let mut base = backdrop(0, 20, 120);
    base.rect(800, 500, 260, 260, 255);
    base.rect(2900, 1400, 120, 120, 255);
    let frame = move |i: usize| {
        let k = if i < 90 { 1.0 - (i as f64 - 10.0) / 60.0 } else { (i as f64 - 100.0) / 60.0 }.clamp(0.0, 1.0);
        base.scaled(k)
    };
    Scene::bare(180, Box::new(frame))
}

fn cuts() -> Scene {
    let mut dark = backdrop(0, 4, 30);
    dark.rect(3000, 1500, 200, 200, 255);
    let bright = backdrop(900, 110, 220);
    let (mut left, mut right) = (blank(8), blank(8));
    left.rect(200, 300, 1400, 1500, 200);
    right.rect(2240, 300, 1400, 1500, 200);
    let frames = [dark.clone(), bright, dark, left.clone(), right.clone(), left, right];
    let frame = move |i: usize| frames.get(i / 30).cloned().unwrap_or_else(|| blank(0));
    Scene::bare(210, Box::new(frame))
}

fn desktop() -> Scene {
    let mut base = blank(28);
    base.rect(0, 0, W, 60, 45);
    base.rect(300, 250, 1700, 1500, 18);
    base.rect(2200, 500, 1300, 1100, 50);
    let mut rng = Rng::new(9);
    for (x0, y0, width, rows) in [(380_i64, 330_i64, 1400_i64, 24_i64), (2280, 580, 1000, 14)] {
        for r in 0..rows {
            let end = x0 + rng.integers(width / 3, width);
            for x in (x0..end).step_by(22) {
                base.rect(x, y0 + 56 * r, 12, 24, 190);
            }
        }
    }
    let frame = move |i: usize| {
        let mut f = base.clone();
        let i = i as i64;
        for k in 0..48 {
            f.rect(200 + 28 * i, 1900 - 13 * i + k, 1 + k * 2 / 3, 1, 255);
        }
        f
    };
    Scene::bare(120, Box::new(frame))
}

fn bright_day() -> Scene {
    let frame = |i: usize| {
        let mut f = backdrop(8 * i as i64, 140, 215);
        f.rect(1000 + 10 * i as i64, 500, 240, 240, 255);
        f.rect(2800, 1300, 100, 100, 255);
        f
    };
    Scene::bare(60, Box::new(frame))
}

fn blink() -> Scene {
    Scene::bare(120, Box::new(|i| boxed(CX, CY, 120, 120, if i % 4 < 2 { 255 } else { 40 }, 40)))
}

/// A video scene by name (see `NAMES`).
#[must_use]
pub fn scene(name: &str) -> Option<Scene> {
    Some(match name {
        "highlight" => highlight(),
        "starfield" => starfield(),
        "subtitles" => subtitles(),
        "game_hud" => game_hud(),
        "fades" => fades(),
        "cuts" => cuts(),
        "desktop" => desktop(),
        "bright_day" => bright_day(),
        "blink" => blink(),
        _ => return None,
    })
}
