//! `scenarios.py`: moving test material and the probe rectangles the scorer reads.
//! Not ported: `grain` and `dark_grain` (they draw numpy's ziggurat normal, not implemented here).

use crate::params::{SCREEN_H, SCREEN_W};
use crate::patterns::{CX, CY, blank, boxed, subtitle};
use crate::rng::Rng;
use crate::scene::{Probe, Scene};

/// The scenes ported from `scenarios.SCENES` (those without the normal-noise generator).
pub const NAMES: [&str; 10] =
    ["step", "fast", "slow", "small", "sparks", "cut", "fade_up", "subtitles", "stars", "blink"];

/// `scenarios._field_probes`: small rectangles spread over the screen.
fn field_probes(code: f64) -> Vec<Probe> {
    let mut v = Vec::new();
    for x in [560, 1360, 2160, 2960] {
        for y in [400, 1080, 1520] {
            v.push(Probe::around("field", x, y, 60, code));
        }
    }
    v
}

/// Frames `[a]*n0 + [b]*n1 + ...` as a lookup from a frame index to a segment.
fn segment(i: usize, lens: &[usize]) -> usize {
    let mut end = 0;
    for (k, n) in lens.iter().enumerate() {
        end += n;
        if i < end {
            return k;
        }
    }
    lens.len().saturating_sub(1)
}

fn step() -> Scene {
    let spot = || vec![Probe::around("spot", CX, CY, 200, 255.0)];
    let frame = |i: usize| if (3..153).contains(&i) { boxed(CX, CY, 200, 200, 255, 0) } else { blank(0) };
    Scene::new(303, 0, Box::new(frame), Box::new(move |_| spot()))
}

fn moving(size: i64, speed: i64) -> Scene {
    let x_at = move |i: usize| 900 + speed * i as i64;
    let probes = move |i: usize| {
        let x = x_at(i);
        let mut v = vec![Probe::around("object", x, CY, size, 255.0)];
        if x - 420 >= 900 {
            v.push(Probe::around("trail", x - 420, CY, size, 0.0));
        }
        v
    };
    Scene::new(70, 90, Box::new(move |i| boxed(x_at(i), CY, size, size, 255, 0)), Box::new(probes))
}

fn sparks() -> Scene {
    let mut rng = Rng::new(4);
    let frames: Vec<Vec<(i64, i64)>> = (0..48)
        .map(|_| {
            let xs = rng.integers_vec(0, SCREEN_W as i64 - 6, 40);
            let ys = rng.integers_vec(0, SCREEN_H as i64 - 6, 40);
            xs.into_iter().zip(ys).collect()
        })
        .collect();
    let frame = move |i: usize| {
        let mut f = blank(24);
        for &(x, y) in frames.get(i).map_or(&[][..], Vec::as_slice) {
            f.fill(x, x + 4, y, y + 4, 230);
        }
        f
    };
    Scene::new(48, 90, Box::new(frame), Box::new(|_| field_probes(24.0)))
}

fn cut() -> Scene {
    let lens = [2, 90, 90];
    let frame = move |i: usize| match segment(i, &lens) {
        1 => boxed(3000, 1500, 200, 200, 255, 12),
        _ => boxed(1200, 700, 1600, 900, 220, 90),
    };
    let probes = move |i: usize| {
        let (a, corner) = if segment(i, &lens) == 1 { (12.0, 255.0) } else { (220.0, 90.0) };
        vec![Probe::around("a", 1200, 700, 200, a), Probe::around("corner", 3000, 1500, 200, corner)]
    };
    Scene::new(182, 90, Box::new(frame), Box::new(probes))
}

fn fade_up() -> Scene {
    let level = |i: usize| (200.0 * i as f64 / 60.0).round_ties_even().min(200.0) as u8;
    let frame = move |i: usize| boxed(1920, 1080, 1280, 720, level(i), 0);
    let probes = move |i: usize| vec![Probe::around("centre", 1920, 1080, 200, f64::from(level(i)))];
    Scene::new(90, 90, Box::new(frame), Box::new(probes))
}

fn subtitles() -> Scene {
    let text = subtitle(255, 0);
    let on = |i: usize| (i / 30) % 2 == 1;
    let frame = move |i: usize| {
        let mut f = boxed(700 + 6 * i as i64, 600, 500, 400, 90, 28);
        if on(i) {
            f.overlay(&text, 255);
        }
        f
    };
    let probes = move |i: usize| {
        let mut v: Vec<Probe> = [(1000, 1870), (1920, 1760), (2860, 1870), (1920, 2080)]
            .iter()
            .map(|&(x, y)| Probe::around("beside", x, y, 50, 28.0))
            .collect();
        if on(i) {
            v.push(Probe::new("text", (1350, 1840, 2490, 2000), 255.0));
        }
        v
    };
    Scene::new(120, 90, Box::new(frame), Box::new(probes))
}

fn stars() -> Scene {
    let speed = 3_i64;
    let mut rng = Rng::new(5);
    let xs = rng.integers_vec(0, SCREEN_W as i64 - 8, 120);
    let ys = rng.integers_vec(0, SCREEN_H as i64 - 8, 120);
    let at = move |i: usize, x0: i64| (x0 + speed * i as i64) % (SCREEN_W as i64 - 8);
    let (px, py) = (xs.clone(), ys.clone());
    let frame = move |i: usize| {
        let mut f = blank(0);
        for (&x0, &y) in xs.iter().zip(&ys) {
            let x = at(i, x0);
            f.fill(x, x + 6, y, y + 6, 255);
        }
        f
    };
    let probes = move |i: usize| {
        let star = |n: usize, (&x0, &y): (&i64, &i64)| {
            let x = at(i, x0);
            Probe::new(&format!("star{n}"), (x, y, x + 6, y + 6), 255.0)
        };
        px.iter().zip(&py).take(30).enumerate().map(|(n, p)| star(n, p)).collect()
    };
    Scene::new(80, 90, Box::new(frame), Box::new(probes))
}

fn blink() -> Scene {
    let frame = |i: usize| boxed(CX, CY, 120, 120, if i % 4 < 2 { 255 } else { 40 }, 40);
    let probes = |_: usize| vec![Probe::around("beside", CX + 100, CY, 40, 40.0)];
    Scene::new(160, 90, Box::new(frame), Box::new(probes))
}

/// A scenario by name (see `NAMES`).
#[must_use]
pub fn scene(name: &str) -> Option<Scene> {
    Some(match name {
        "step" => step(),
        "fast" => moving(120, 16),
        "slow" => moving(120, 3),
        "small" => moving(40, 8),
        "sparks" => sparks(),
        "cut" => cut(),
        "fade_up" => fade_up(),
        "subtitles" => subtitles(),
        "stars" => stars(),
        "blink" => blink(),
        _ => return None,
    })
}
