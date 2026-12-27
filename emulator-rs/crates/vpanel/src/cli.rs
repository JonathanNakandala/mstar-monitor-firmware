//! The options shared by the exporter (`vpanel`) and the live window (`vpanel-window`), and the session they make.

use std::path::{Path, PathBuf};

use clap::{Args, ValueEnum};
use fald_sim::optics::Optics;

use crate::closed::Link;
use crate::compose::Layout;
use crate::firmware::Mode;
use crate::patch;
use crate::picture::StatSource;
use crate::session::{Config, Patched, Session};
use crate::source::{self, Source, Square};

const DUMP: &str = "firmware-library/UP2718Q-full-1.bin";

/// `--mode`.
#[derive(Clone, Copy, Debug, ValueEnum)]
pub enum ModeArg {
    /// Smart HDR Normal.
    Normal,
    /// Smart HDR Vivid.
    Vivid,
}

/// `--stat`.
#[derive(Clone, Copy, Debug, ValueEnum)]
pub enum StatArg {
    /// Largest of R, G, B.
    Max,
    /// BT.709 luma.
    Luma,
}

/// `--closed-loop`.
#[derive(Clone, Copy, Debug, ValueEnum)]
pub enum LinkArg {
    /// HDMI 1.
    Hdmi,
    /// `DisplayPort`.
    Dp,
}

/// Source, firmware, optics and view.
#[derive(Args, Clone, Debug)]
pub struct Common {
    /// The 16 MiB flash dump [default: firmware-library/UP2718Q-full-1.bin].
    #[arg(long)]
    pub dump: Option<PathBuf>,
    /// `square`, or a fald-core scene: `vid_subtitles`, `vid_starfield`, `scn_stars`, `vid_blink`, ...
    #[arg(long, default_value = "square", conflicts_with_all = ["png", "video"])]
    pub pattern: String,
    /// A directory of PNG frames, shown in name order at 60 per second.
    #[arg(long, conflicts_with = "video")]
    pub png: Option<PathBuf>,
    /// A video file, decoded by ffmpeg to 3840x2160 at 60 frames/s (PQ/HDR video is not converted).
    #[arg(long)]
    pub video: Option<PathBuf>,
    /// Side of the square, panel pixels.
    #[arg(long, default_value_t = 200)]
    pub size: i64,
    /// Square speed, panel pixels per update (60/s).
    #[arg(long, default_value_t = 16)]
    pub speed: i64,
    /// Square code.
    #[arg(long, default_value_t = 255)]
    pub level: u8,
    /// Background code behind the square.
    #[arg(long, default_value_t = 0)]
    pub background: u8,
    /// Smart HDR mode.
    #[arg(long, value_enum, default_value = "normal")]
    pub mode: ModeArg,
    /// The firmware runs its own main loop with a modelled HDR10 source on this cable, enters HDR by itself and dims
    /// from its vsync interrupt; no firmware function is called for it.
    #[arg(long, value_enum, num_args = 0..=1, default_missing_value = "hdmi")]
    pub closed_loop: Option<LinkArg>,
    /// A mstarfw patch .toml (application byte edits) shown beside stock.
    #[arg(long)]
    pub patch: Option<PathBuf>,
    /// How colour pixels enter the zone statistics (assumed).
    #[arg(long, value_enum, default_value = "max")]
    pub stat: StatArg,
    /// Updates between a picture and its backlight (assumed).
    #[arg(long, default_value_t = 1)]
    pub latency: usize,
    /// Updates on the first picture before the output starts.
    #[arg(long, default_value_t = 300)]
    pub lead_in: usize,
    /// Code 255 of the screen view, cd/m2 [default: the assumed peak].
    #[arg(long)]
    pub white: Option<f32>,
    /// 768x432 views instead of 384x216.
    #[arg(long)]
    pub full: bool,
    /// LED spread core sigma, zone pitches (assumed).
    #[arg(long, default_value_t = 0.6)]
    pub sigma: f64,
    /// Share of light in the wide tail (assumed).
    #[arg(long, default_value_t = 0.15)]
    pub tail_weight: f64,
    /// Tail sigma, zone pitches (assumed).
    #[arg(long, default_value_t = 1.5)]
    pub tail_sigma: f64,
    /// LCD native contrast (assumed).
    #[arg(long, default_value_t = 1000.0)]
    pub contrast: f64,
    /// LCD gamma (assumed).
    #[arg(long, default_value_t = 2.2)]
    pub gamma: f64,
    /// Luminance with every zone full, cd/m2 (assumed).
    #[arg(long, default_value_t = 1200.0)]
    pub peak: f64,
    /// Reflected ambient light, cd/m2 (assumed).
    #[arg(long, default_value_t = 0.0)]
    pub ambient: f64,
}

fn find_dump(given: Option<&Path>) -> PathBuf {
    given.map_or_else(
        || {
            let here = PathBuf::from(DUMP);
            if here.is_file() { here } else { Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..").join(DUMP) }
        },
        Path::to_path_buf,
    )
}

fn file_name(p: &Path) -> String {
    p.file_stem().map_or_else(String::new, |s| s.to_string_lossy().into_owned())
}

impl Common {
    fn source(&self) -> Result<(String, Source), String> {
        if let Some(dir) = &self.png {
            let files = source::png_files(dir)?;
            return Ok((format!("PNG {} ({} FILES)", file_name(dir), files.len()), Source::Png(files)));
        }
        if let Some(file) = &self.video {
            return Ok((format!("VIDEO {}", file_name(file)), source::video_source(file)?));
        }
        if self.pattern == "square" {
            let s = Square {
                size: self.size,
                speed: self.speed.abs(),
                level: self.level,
                background: self.background,
                phase: 0,
            };
            return Ok((s.describe(), Source::Square(s)));
        }
        let scene = source::scene(&self.pattern).ok_or_else(|| format!("unknown pattern {:?}", self.pattern))?;
        Ok((format!("SCENE {}", self.pattern), Source::Scene(scene)))
    }

    fn config(&self) -> Result<Config, String> {
        let patch = self
            .patch
            .as_ref()
            .map(|p| {
                let text = std::fs::read_to_string(p).map_err(|e| format!("{}: {e}", p.display()))?;
                Ok::<_, String>(Patched { name: file_name(p), edits: patch::parse(&text)? })
            })
            .transpose()?;
        let optics = Optics {
            sigma: self.sigma,
            tail_weight: self.tail_weight,
            tail_sigma: self.tail_sigma,
            contrast: self.contrast,
            gamma: self.gamma,
            peak: self.peak,
            ambient: self.ambient,
        };
        Ok(Config {
            mode: match self.mode {
                ModeArg::Normal => Mode::Normal,
                ModeArg::Vivid => Mode::Vivid,
            },
            patch,
            optics,
            stat: match self.stat {
                StatArg::Max => StatSource::Max,
                StatArg::Luma => StatSource::Luma,
            },
            latency: self.latency,
            lead_in: self.lead_in,
            closed: self.closed_loop.map(|l| match l {
                LinkArg::Hdmi => Link::Hdmi,
                LinkArg::Dp => Link::Dp,
            }),
            layout: Layout { shrink: if self.full { 1 } else { 2 }, white: self.white.unwrap_or(self.peak as f32) },
        })
    }

    /// Reads the dump, the patch and the source, and boots.
    ///
    /// # Errors
    /// Anything that stops the set-up.
    pub fn session(&self) -> Result<Session, String> {
        let (name, source) = self.source()?;
        let config = self.config()?;
        let dump = find_dump(self.dump.as_deref());
        let image = emu_core::dump::read(&dump).map_err(|e| format!("{}: {e} (give --dump)", dump.display()))?;
        Session::new(&image, &name.to_uppercase(), source, config)
    }
}
