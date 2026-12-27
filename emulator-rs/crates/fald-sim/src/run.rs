//! `fald-sim run`: dim a scene with the fald-core chain, render the luminance of chosen frames, write the files.

use std::fmt::Write as _;
use std::path::{Path, PathBuf};

use fald_core::{Dimmer, Firmware, Frame, Grid, Layout, Params, patterns, scenarios, video};

use crate::html::{Slide, page};
use crate::lum::{LumFrame, Still, render, still_metrics};
use crate::optics::{Comp, H, Optics, W};
use crate::view::{SHADOW_WHITE, WHITE, pair, tone};
use crate::{gif, png};

/// Settings of one run.
#[derive(Clone, Debug)]
pub struct Config {
    /// Light spread and LCD.
    pub optics: Optics,
    /// Pixel compensation.
    pub comp: Comp,
    /// Cap on the compensation gain.
    pub max_gain: f32,
    /// Dimming interrupts between a picture and the LED update that reflects it.
    pub latency: usize,
    /// Show every `every`-th frame (0 = about 24 frames).
    pub every: usize,
    /// The zone grid.
    pub layout: Layout,
    /// The dimming settings (blend, fade values, power budget and so on).
    pub params: Params,
}

impl Default for Config {
    fn default() -> Self {
        Self {
            optics: Optics::default(),
            comp: Comp::None,
            max_gain: f32::INFINITY,
            latency: 1,
            every: 0,
            layout: Layout::DELL,
            params: Params::default(),
        }
    }
}

/// Names accepted by `--scene`: `still_NAME`, `scn_NAME`, `vid_NAME`, or a bare name (looked up in that order).
#[must_use]
pub fn scene_names() -> Vec<String> {
    let mut v: Vec<String> = patterns::STILL_NAMES.iter().map(|n| format!("still_{n}")).collect();
    v.extend(scenarios::NAMES.iter().map(|n| format!("scn_{n}")));
    v.extend(video::NAMES.iter().map(|n| format!("vid_{n}")));
    v
}

/// A source of pictures: how many, the lead-in, and the picture at an index.
pub struct Source {
    len: usize,
    lead_in: usize,
    still: bool,
    make: Box<dyn Fn(usize) -> Frame>,
}

/// Look a scene up by name.
#[must_use]
pub fn source(name: &str) -> Option<Source> {
    let (prefix, bare) =
        name.split_once('_').filter(|(p, _)| ["still", "scn", "vid"].contains(p)).map_or(("", name), |(p, b)| (p, b));
    let allowed = |p: &str| prefix.is_empty() || prefix == p;
    if allowed("still")
        && let Some(f) = patterns::still(bare)
    {
        return Some(Source { len: 1, lead_in: 0, still: true, make: Box::new(move |_| f.clone()) });
    }
    let scene = if allowed("scn") { scenarios::scene(bare) } else { None }
        .or_else(|| if allowed("vid") { video::scene(bare) } else { None })?;
    Some(Source { len: scene.len, lead_in: scene.lead_in, still: false, make: Box::new(move |i| scene.frame(i)) })
}

/// One rendered frame.
pub struct Shown {
    /// Frame index.
    pub index: usize,
    /// Luminance, cd/m2, simulation grid.
    pub lum: Vec<f32>,
    /// Still-picture metrics of the frame.
    pub metrics: Still,
}

/// Dim and render. Stills use the steady state; scenes run the chain with `lead_in` copies of the first frame.
#[must_use]
pub fn simulate(src: &Source, cfg: &Config) -> Vec<Shown> {
    let every = if cfg.every > 0 { cfg.every } else { src.len.div_ceil(24).max(1) };
    let mut dimmer = Dimmer::new(Firmware::default(), cfg.params.clone());
    let mut queue: Vec<Grid> = Vec::new();
    let first = (src.make)(0);
    let mut step = |f: &Frame, dimmer: &mut Dimmer| {
        let (avg, peak) = f.block_stats_on(cfg.layout);
        queue.push(dimmer.frame(&avg, &peak).0);
        let zero = || Grid::new(cfg.layout.cols(), cfg.layout.rows(), 0);
        queue.get((queue.len() - 1).saturating_sub(cfg.latency)).cloned().unwrap_or_else(zero)
    };
    for _ in 0..src.lead_in {
        let _ = step(&first, &mut dimmer);
    }
    let mut shown = Vec::new();
    for i in 0..src.len {
        let frame = (src.make)(i);
        let duty = if src.still {
            let (avg, peak) = frame.block_stats_on(cfg.layout);
            dimmer.steady(&avg, &peak).0
        } else {
            step(&frame, &mut dimmer)
        };
        if i % every == 0 || i + 1 == src.len {
            let lf = LumFrame::new(frame);
            let (lum, _) = render(&lf, &duty, &cfg.optics, cfg.comp, cfg.max_gain);
            let metrics = still_metrics(&lf, &duty, &cfg.optics, cfg.comp, None, cfg.max_gain);
            shown.push(Shown { index: i, lum, metrics });
        }
    }
    shown
}

fn caption(s: &Shown) -> String {
    let m = &s.metrics;
    let mut c = format!(
        "frame {}  highlight {:.1} nits  power {:.3}  pq_error {:.2}",
        s.index, m.highlight_nits, m.power, m.pq_error
    );
    if let Some(h) = m.halo {
        let _ = write!(c, "  halo max {:.3} nits  radius {} px  glow {:.4}", h.max_nits, h.radius_px, h.glow_area);
    }
    c
}

fn metrics_json(name: &str, shown: &[Shown]) -> String {
    let rows: Vec<String> = shown
        .iter()
        .map(|s| {
            let m = &s.metrics;
            let mut r = format!(
                "{{\"frame\":{},\"highlight_nits\":{},\"power\":{},\"pq_error\":{},\"clipped\":{}",
                s.index, m.highlight_nits, m.power, m.pq_error, m.clipped
            );
            if let Some(h) = m.halo {
                let _ = write!(
                    r,
                    ",\"halo_max_nits\":{},\"halo_radius_px\":{},\"glow_area\":{},\"black_far_nits\":{}",
                    h.max_nits, h.radius_px, h.glow_area, h.black_far_nits
                );
            }
            r + "}"
        })
        .collect();
    format!("{{\"scene\":\"{}\",\"frames\":[{}]}}\n", name.replace(['"', '\\'], ""), rows.join(","))
}

/// Write PNGs, `scene.gif`, `index.html` and `metrics.json` into `out`; returns the paths written.
///
/// # Errors
/// On file system errors.
pub fn write_outputs(name: &str, shown: &[Shown], out: &Path) -> std::io::Result<Vec<PathBuf>> {
    std::fs::create_dir_all(out)?;
    let mut paths = Vec::new();
    let mut put = |file: &str, bytes: &[u8]| -> std::io::Result<()> {
        let p = out.join(file);
        std::fs::write(&p, bytes)?;
        paths.push(p);
        Ok(())
    };
    let (mut slides, mut gif_frames) = (Vec::new(), Vec::new());
    for s in shown {
        let (main, shadow) = (tone(&s.lum, WHITE), tone(&s.lum, SHADOW_WHITE));
        let enc = |grey: &[u8], w: usize, h: usize| png::encode(w, h, 1, grey).unwrap_or_default();
        put(&format!("lum_{:04}.png", s.index), &enc(&main, W, H))?;
        put(&format!("shadow_{:04}.png", s.index), &enc(&shadow, W, H))?;
        let (hm, hs) = (crate::view::half(&main), crate::view::half(&shadow));
        slides.push(Slide { main: enc(&hm, W / 2, H / 2), shadow: enc(&hs, W / 2, H / 2), caption: caption(s) });
        gif_frames.push(pair(&main, &shadow));
    }
    if let Some(g) = gif::encode(W as u16, (H / 2) as u16, &gif_frames, 8) {
        put("scene.gif", &g)?;
    }
    put("index.html", page(name, &slides, 130).as_bytes())?;
    put("metrics.json", metrics_json(name, shown).as_bytes())?;
    Ok(paths)
}
