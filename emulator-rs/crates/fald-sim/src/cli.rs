//! The options of `fald-sim run`.

use std::path::PathBuf;

use fald_core::Layout;

use crate::profile::{DEFAULT, Profile, profile};
use crate::run::Config;
use crate::{Comp, Optics};

/// The `--help` text.
pub const HELP: &str = "usage: fald-sim list
       fald-sim run --scene NAME --out DIR [options]

Simulates local dimming on a built-in picture. The light is modelled and assumed, not measured.
For your own picture: python -m fald_sim.picture --help.

example:
  fald-sim run --scene still_subtitle --zones 32x18 --out out/subtitle

monitor:
  --profile dell-up2718q|ktc-gp27u   settings and zone grid (default dell-up2718q)
  --zones WxH          another grid, such as 64x36, 8x1 or 1x1; the light spread scales with zone size
  --mode normal|vivid  picture mode
  --up N, --down N     share of the old level kept while rising / falling, of 256 (lower is faster)
  --blend 0..8         zone level: 0 = average pixel .. 8 = brightest
  --power-limit F      total backlight as a share of all zones full, above 0 to 1 (default: the profile's)
optics (all assumed):
  --sigma S | --sigma-px PX  light spread of one zone, in zone sizes (default 0.6) or panel pixels
  --tail-weight W      share of the light in a second, wider spread, 0 to 1 (default 0.15)
  --tail-sigma S       width of that wider spread, in zone sizes (default 1.5)
  --contrast C         LCD contrast without dimming (default 1000)
  --gamma G            LCD gamma: how the pixel value maps to light let through (default 2.2)
  --peak P             white with every zone full, cd/m2 (default 1200)
  --ambient A          room light reflected by the screen, cd/m2 (default 0)
run:
  --comp none|zones|model  brighten pixels where the backlight is low: not at all, judged by each zone's own
                       level, or by the light spread with the profile's optics (default none)
  --max-gain G         with --comp: most a pixel value is multiplied by (default: no limit)
  --latency N          updates (1/60 s) between a picture and the LEDs that follow it (default 1)
  --every N            write every Nth frame (default 0: about 24 frames)
";

/// A parsed `run` command.
pub struct Run {
    /// Scene name.
    pub scene: String,
    /// Output folder.
    pub out: PathBuf,
    /// Settings.
    pub config: Config,
    /// What is simulated, to print.
    pub describe: String,
}

fn number(args: &mut std::slice::Iter<'_, String>, flag: &str) -> Result<f64, String> {
    args.next()
        .and_then(|v| v.parse().ok())
        .filter(|v: &f64| v.is_finite())
        .ok_or_else(|| format!("{flag} needs a number"))
}

fn text(args: &mut std::slice::Iter<'_, String>, flag: &str) -> Result<String, String> {
    args.next().cloned().ok_or_else(|| format!("{flag} needs a value"))
}

/// The options as written, before they are checked against each other.
#[derive(Default)]
struct Given {
    scene: Option<String>,
    out: Option<PathBuf>,
    profile: Option<String>,
    mode: Option<String>,
    zones: Option<String>,
    comp: Option<String>,
    up: Option<i64>,
    down: Option<i64>,
    blend: Option<i64>,
    share: Option<f64>,
    sigma: Option<f64>,
    sigma_px: Option<f64>,
    tail_sigma: Option<f64>,
    tail_weight: Option<f64>,
    contrast: Option<f64>,
    gamma: Option<f64>,
    peak: Option<f64>,
    ambient: Option<f64>,
}

fn read(args: &[String], cfg: &mut Config) -> Result<Given, String> {
    let mut g = Given::default();
    let mut it = args.iter();
    while let Some(flag) = it.next() {
        match flag.as_str() {
            "--scene" => g.scene = Some(text(&mut it, flag)?),
            "--out" => g.out = Some(PathBuf::from(text(&mut it, flag)?)),
            "--profile" => g.profile = Some(text(&mut it, flag)?),
            "--zones" => g.zones = Some(text(&mut it, flag)?),
            "--mode" => g.mode = Some(text(&mut it, flag)?),
            "--comp" => g.comp = Some(text(&mut it, flag)?),
            "--up" => g.up = Some(number(&mut it, flag)? as i64),
            "--down" => g.down = Some(number(&mut it, flag)? as i64),
            "--blend" => g.blend = Some(number(&mut it, flag)? as i64),
            "--power-limit" => g.share = Some(number(&mut it, flag)?),
            "--sigma" => g.sigma = Some(number(&mut it, flag)?),
            "--sigma-px" => g.sigma_px = Some(number(&mut it, flag)?),
            "--tail-sigma" => g.tail_sigma = Some(number(&mut it, flag)?),
            "--tail-weight" => g.tail_weight = Some(number(&mut it, flag)?),
            "--every" => cfg.every = number(&mut it, flag)? as usize,
            "--latency" => cfg.latency = number(&mut it, flag)? as usize,
            "--max-gain" => cfg.max_gain = number(&mut it, flag)? as f32,
            "--contrast" => g.contrast = Some(number(&mut it, flag)?),
            "--gamma" => g.gamma = Some(number(&mut it, flag)?),
            "--peak" => g.peak = Some(number(&mut it, flag)?),
            "--ambient" => g.ambient = Some(number(&mut it, flag)?),
            other => return Err(format!("unknown option {other}")),
        }
    }
    Ok(g)
}

/// The profile in its mode, on its grid, with the changes asked for.
fn monitor(g: &Given, mode: &str) -> Result<Profile, String> {
    let mut p = profile(g.profile.as_deref().unwrap_or(DEFAULT.0), mode)?;
    if let Some(z) = &g.zones {
        p.set_layout(Layout::parse(z).ok_or_else(|| format!("--zones is ACROSSxDOWN up to 128x72, not {z}"))?);
    }
    for (flag, value, max, slot) in [
        ("--up", g.up, 255, &mut p.params.up),
        ("--down", g.down, 255, &mut p.params.down),
        ("--blend", g.blend, 8, &mut p.params.blend),
    ] {
        if let Some(v) = value {
            if !(0..=max).contains(&v) {
                return Err(format!("{flag} is 0 to {max}"));
            }
            *slot = v;
        }
    }
    if let Some(f) = g.share {
        if !(f > 0.0 && f <= 1.0) {
            return Err("--power-limit is above 0 and at most 1".to_string());
        }
        p.params.budget = (f * p.layout.zones() as f64 * 1600.0) as i64;
    }
    Ok(p)
}

/// The profile's optics with the changes asked for: the spread in zone sizes, and every value checked.
fn optics(g: &Given, mut o: Optics, layout: Layout) -> Result<Optics, String> {
    let (mut sigma, mut tail_sigma) = (g.sigma, g.tail_sigma);
    if let Some(px) = g.sigma_px {
        let core = px / layout.pitch(); // the wide part keeps its ratio to the core
        tail_sigma = tail_sigma.or(Some(o.tail_sigma * core / o.sigma));
        sigma = Some(core);
    }
    o.sigma = sigma.unwrap_or(o.sigma);
    o.tail_sigma = tail_sigma.unwrap_or(o.tail_sigma);
    o.tail_weight = g.tail_weight.unwrap_or(o.tail_weight);
    o.contrast = g.contrast.unwrap_or(o.contrast);
    o.gamma = g.gamma.unwrap_or(o.gamma);
    o.peak = g.peak.unwrap_or(o.peak);
    o.ambient = g.ambient.unwrap_or(o.ambient);
    let positive = [o.sigma, o.tail_sigma, o.peak, o.gamma].iter().all(|&v| v > 0.0);
    if !positive || o.contrast < 1.0 || !(0.0..=1.0).contains(&o.tail_weight) {
        return Err(
            "sigma, tail-sigma, peak and gamma are above 0, contrast at least 1, tail-weight 0 to 1".to_string()
        );
    }
    Ok(o)
}

/// Parse the arguments after `run`.
///
/// # Errors
/// A message for an unknown option or a value out of range.
pub fn parse(args: &[String]) -> Result<Run, String> {
    let mut cfg = Config::default();
    let g = read(args, &mut cfg)?;
    let mode = g.mode.clone().unwrap_or_else(|| DEFAULT.1.to_string());
    let p = monitor(&g, &mode)?;
    let o = optics(&g, p.optics, p.layout)?;
    cfg.optics = o;
    cfg.comp = match g.comp.as_deref().unwrap_or("none") {
        "none" => Comp::None,
        "zones" => Comp::Zones,
        "model" => Comp::Model(p.optics),
        other => return Err(format!("--comp: {other}")),
    };
    let own = profile(&p.id, &mode)?.layout == p.layout;
    let grid = if own { "its own grid" } else { "another grid: every behaviour value is assumed for this one" };
    let describe = format!(
        "{} ({mode}), {}x{} zones ({grid}), spread {:.2} zone sizes = {:.0} px\nassumed: {}; no curve tables loaded",
        p.title,
        p.layout.cols(),
        p.layout.rows(),
        o.sigma,
        o.sigma * p.layout.pitch(),
        p.assumed
    );
    (cfg.layout, cfg.params) = (p.layout, p.params);
    let (scene, out) = (g.scene.ok_or("--scene is required")?, g.out.ok_or("--out is required")?);
    Ok(Run { scene, out, config: cfg, describe })
}
