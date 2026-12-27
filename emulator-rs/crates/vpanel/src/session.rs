//! One run: a source, one booted firmware per variant, the optics, and the canvas of each update.

use std::collections::VecDeque;
use std::time::{Duration, Instant};

use emu_devices::picture_stats;
use emu_window::frame::Frame;
use fald_core::Grid;
use fald_sim::optics::{H, Kernel, Optics, W};

use crate::closed::{Link, Signal};
use crate::compose::{Layout, Row, compose};
use crate::firmware::{Mode, Panel};
use crate::patch::Edit;
use crate::picture::{Picture, StatSource};
use crate::provenance;
use crate::render::{Cells, Measures, join, measure, screen};
use crate::source::Source;

/// A patch to show beside stock.
#[derive(Clone, Debug)]
pub struct Patched {
    /// Name shown (the file name).
    pub name: String,
    /// Its edits.
    pub edits: Vec<Edit>,
}

/// Everything about a run but the source.
#[derive(Clone, Debug)]
pub struct Config {
    /// Smart HDR choice.
    pub mode: Mode,
    /// Patch to compare with stock.
    pub patch: Option<Patched>,
    /// Physical assumptions.
    pub optics: Optics,
    /// Colour to statistics rule.
    pub stat: StatSource,
    /// Updates between a picture and its backlight.
    pub latency: usize,
    /// Updates on the first picture before the output starts.
    pub lead_in: usize,
    /// Canvas layout.
    pub layout: Layout,
    /// Run the closed loop, with an HDR10 source on this cable.
    pub closed: Option<Link>,
}

struct Variant {
    name: String,
    panel: Panel,
    queue: VecDeque<Grid>,
}

/// Where the time of a run went.
#[derive(Clone, Copy, Debug, Default)]
pub struct Times {
    /// Updates made (lead-in excluded).
    pub updates: u64,
    /// Reading or generating pictures, statistics, LCD cells.
    pub input: Duration,
    /// Emulated firmware (all variants).
    pub firmware: Duration,
    /// Optics model and canvas.
    pub render: Duration,
    /// Firmware instructions (all variants).
    pub instructions: u64,
}

impl Times {
    /// Updates per second over the three parts.
    #[must_use]
    pub fn rate(&self) -> f64 {
        self.updates as f64 / (self.input + self.firmware + self.render).as_secs_f64().max(1e-9)
    }
}

/// One update's output.
pub struct Update {
    /// The canvas.
    pub canvas: Frame,
    /// Per variant: name, measures and the shown zone duty.
    pub variants: Vec<(String, Measures, Grid)>,
}

/// A run in progress.
pub struct Session {
    config: Config,
    source: Source,
    variants: Vec<Variant>,
    next: u64,
    /// A picture already read from a source that cannot be asked twice.
    held: Option<Picture>,
    footer: Vec<String>,
    kernel: Kernel,
    /// Timing so far.
    pub times: Times,
}

impl Session {
    /// Boots the variants and settles them on the first picture.
    ///
    /// # Errors
    /// A boot, patch or source failure.
    pub fn new(image: &[u8], source_name: &str, mut source: Source, config: Config) -> Result<Self, String> {
        // The first picture is fetched once for the lead-in and again as update 0; a video keeps it.
        let first = source.picture(0)?.ok_or("the source has no picture")?;
        let (avg, peak) = first.statistics(config.stat);
        let whole = first.frame_statistics();
        let boot = |edits: &[Edit]| match config.closed {
            None => Panel::boot(image, edits, config.mode),
            Some(link) => Panel::boot_closed(image, edits, config.mode, link, Signal::Hdr10, (&avg, &peak, whole)),
        };
        let mut variants = vec![Variant { name: "STOCK".to_string(), panel: boot(&[])?, queue: VecDeque::new() }];
        if let Some(p) = &config.patch {
            variants.push(Variant {
                name: format!("PATCHED {}", p.name),
                panel: boot(&p.edits)?,
                queue: VecDeque::new(),
            });
        }
        for v in &mut variants {
            for _ in 0..config.lead_in {
                let duty = v.panel.update(&avg, &peak)?;
                push(&mut v.queue, duty, config.latency);
            }
            v.panel.refresh_settings()?;
        }
        let panels: Vec<(&str, &Panel)> = variants.iter().map(|v| (v.name.as_str(), &v.panel)).collect();
        let footer = provenance::lines(source_name, &config, &panels);
        let held = matches!(source, Source::Video(_)).then_some(first);
        let kernel = Kernel::new(&config.optics, W, H);
        Ok(Self { config, source, variants, next: 0, held, footer, kernel, times: Times::default() })
    }

    /// The provenance lines (also drawn under every picture).
    #[must_use]
    pub fn provenance(&self) -> &[String] {
        &self.footer
    }

    /// Makes the moving square larger or faster (nothing for other sources).
    pub fn adjust_square(&mut self, size: i64, speed: i64) {
        if let Source::Square(s) = &mut self.source {
            s.adjust(self.next, size, speed);
            if let Some(line) = self.footer.first_mut() {
                *line = provenance::title(&s.describe(), self.config.mode);
            }
        }
    }

    /// Pictures in one pass of the source.
    #[must_use]
    pub fn source_len(&self) -> Option<u64> {
        self.source.len()
    }

    /// The settings the run was made with.
    #[must_use]
    pub fn config(&self) -> &Config {
        &self.config
    }

    /// One 60 Hz update; `None` when the source has ended.
    ///
    /// # Errors
    /// A source or firmware failure.
    pub fn step(&mut self) -> Result<Option<Update>, String> {
        let start = Instant::now();
        let picture = match self.held.take() {
            Some(p) => p,
            None => match self.source.picture(self.next)? {
                Some(p) => p,
                None => return Ok(None),
            },
        };
        let (avg, peak, cells, whole) = read_picture(&picture, &self.config);
        let input_done = Instant::now();
        let mut shown = Vec::with_capacity(self.variants.len());
        for v in &mut self.variants {
            let before = v.panel.instructions();
            if let Some(f) = whole {
                v.panel.publish(f);
            }
            let duty = v.panel.update(&avg, &peak)?;
            self.times.instructions += v.panel.instructions() - before;
            push(&mut v.queue, duty, self.config.latency);
            shown.push(v.queue.front().cloned().ok_or("empty backlight queue")?);
        }
        let firmware_done = Instant::now();
        let (screens, measures) = light(&shown, &cells, &self.config.optics, &self.kernel);
        let rows: Vec<Row<'_>> = self
            .variants
            .iter()
            .zip(screens.iter().zip(&shown))
            .zip(&measures)
            .map(|((v, (screen, duty)), m)| Row {
                name: &v.name,
                numbers: format!(
                    "UPDATE {:05}  PEAK {:6.1} NIT  WHITE AREA {:6.1} NIT  HALO {:6.3} NIT  GLOW {:4.1}%  LED DRIVE {:4.1}%",
                    self.next,
                    m.peak,
                    m.white,
                    m.halo,
                    m.glow * 100.0,
                    m.drive * 100.0
                ),
                screen,
                duty,
            })
            .collect();
        let canvas = compose(self.config.layout, &cells.input, &rows, &self.footer);
        drop(rows);
        let variants =
            self.variants.iter().zip(measures).zip(shown).map(|((v, m), d)| (v.name.clone(), m, d)).collect();
        self.next += 1;
        self.times.updates += 1;
        self.times.input += input_done - start;
        self.times.firmware += firmware_done - input_done;
        self.times.render += firmware_done.elapsed();
        Ok(Some(Update { canvas, variants }))
    }
}

/// Zone average and maximum, LCD cells and (closed loop) whole-picture statistics. The three readings of the picture
/// are independent and each goes over 8 million pixels or more, so they run side by side.
fn read_picture(picture: &Picture, config: &Config) -> (Grid, Grid, Cells, Option<picture_stats::Frame>) {
    std::thread::scope(|s| {
        let cells = s.spawn(|| Cells::new(picture, &config.optics));
        let whole = config.closed.map(|_| s.spawn(|| picture.frame_statistics()));
        let (avg, peak) = picture.statistics(config.stat);
        (avg, peak, join(cells), whole.map(join))
    })
}

/// The screen of every variant and its numbers, one thread per variant.
fn light(shown: &[Grid], cells: &Cells, optics: &Optics, kernel: &Kernel) -> (Vec<Vec<Vec<f32>>>, Vec<Measures>) {
    std::thread::scope(|s| {
        let workers: Vec<_> = shown
            .iter()
            .map(|d| {
                s.spawn(move || {
                    let lit = screen(cells, d, optics, kernel);
                    let m = measure(&lit, cells, d);
                    (lit, m)
                })
            })
            .collect();
        workers.into_iter().map(join).unzip()
    })
}

/// Keeps the newest `latency + 1` duties: the front is the one shown.
fn push(queue: &mut VecDeque<Grid>, duty: Grid, latency: usize) {
    queue.push_back(duty);
    while queue.len() > latency + 1 {
        queue.pop_front();
    }
}
