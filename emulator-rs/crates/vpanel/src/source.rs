//! Where pictures come from: the moving square, the named scenes of `fald-core`, a directory of PNG files, or a video
//! file decoded by `ffmpeg`. One picture per 60 Hz update. Input values are used as panel codes: the monitor's signal
//! processing between input and panel (PQ, tone map, matrices, gamma) is not applied.

use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdout, Command, Stdio};

use fald_core::params::{SCREEN_H, SCREEN_W};
use fald_core::scene::Scene;
use fald_core::{Frame, scenarios, video};

use crate::picture::Picture;

/// The moving square.
#[derive(Clone, Copy, Debug)]
pub struct Square {
    /// Side in panel pixels.
    pub size: i64,
    /// Panel pixels per update (60 per second); it bounces between the left and right edges.
    pub speed: i64,
    /// Code of the square.
    pub level: u8,
    /// Code of the background.
    pub background: u8,
    /// Offset along the bounce path, so that a change of speed does not move the square.
    pub phase: i64,
}

impl Default for Square {
    fn default() -> Self {
        Self { size: 200, speed: 16, level: 255, background: 0, phase: 0 }
    }
}

impl Square {
    /// The text that names it.
    #[must_use]
    pub fn describe(&self) -> String {
        format!("SQUARE {} PX CODE {} ON {} AT {} PX/UPDATE", self.size, self.level, self.background, self.speed)
    }

    /// Changes size and speed at update `i`.
    pub fn adjust(&mut self, i: u64, size: i64, speed: i64) {
        let at = |speed: i64| i64::try_from(i).unwrap_or(0) * speed;
        self.phase += at(self.speed) - at((self.speed + speed).max(0));
        self.speed = (self.speed + speed).max(0);
        self.size = (self.size + size).clamp(8, SCREEN_H as i64);
    }

    /// The picture of update `i`.
    #[must_use]
    pub fn frame(&self, i: u64) -> Frame {
        let size = self.size.clamp(1, SCREEN_H as i64);
        let span = SCREEN_W as i64 - size;
        let x = if span == 0 {
            0
        } else {
            let p = (i64::try_from(i).unwrap_or(0) * self.speed + self.phase).rem_euclid(2 * span);
            if p > span { 2 * span - p } else { p }
        };
        let mut f = Frame::blank(self.background);
        f.rect(x, (SCREEN_H as i64 - size) / 2, size, size, self.level);
        f
    }
}

/// A source of pictures.
pub enum Source {
    /// The moving square (endless).
    Square(Square),
    /// A named scene; it repeats.
    Scene(Scene),
    /// PNG files, in name order.
    Png(Vec<PathBuf>),
    /// Raw RGB frames from a running `ffmpeg`.
    Video(Video),
}

/// A running `ffmpeg`.
pub struct Video {
    child: Child,
    out: ChildStdout,
}

impl Drop for Video {
    fn drop(&mut self) {
        // Our own child: stop it if the run ends before the file does.
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

/// A scene by name (`scn_X`, `vid_X`, or a bare name: `scn_` first).
#[must_use]
pub fn scene(name: &str) -> Option<Scene> {
    if let Some(n) = name.strip_prefix("scn_") {
        return scenarios::scene(n);
    }
    if let Some(n) = name.strip_prefix("vid_") {
        return video::scene(n);
    }
    scenarios::scene(name).or_else(|| video::scene(name))
}

/// The PNG files of a directory, sorted by name.
///
/// # Errors
/// An unreadable directory, or one without PNG files.
pub fn png_files(dir: &Path) -> Result<Vec<PathBuf>, String> {
    let entries = std::fs::read_dir(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    let mut files: Vec<PathBuf> = entries
        .filter_map(Result::ok)
        .map(|e| e.path())
        .filter(|p| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("png")))
        .collect();
    files.sort();
    if files.is_empty() {
        return Err(format!("no .png files in {}", dir.display()));
    }
    Ok(files)
}

/// Starts `ffmpeg` on `file`: scaled into 3840x2160 (bars where the shape differs), resampled to 60 frames/s.
///
/// # Errors
/// `ffmpeg` is not installed or the file is missing.
pub fn video_source(file: &Path) -> Result<Source, String> {
    if !file.is_file() {
        return Err(format!("{}: no such file", file.display()));
    }
    let filter = format!(
        "scale={SCREEN_W}:{SCREEN_H}:force_original_aspect_ratio=decrease,pad={SCREEN_W}:{SCREEN_H}:(ow-iw)/2:(oh-ih)/2,fps=60"
    );
    let mut child = Command::new("ffmpeg")
        .args(["-nostdin", "-loglevel", "error", "-i"])
        .arg(file)
        .args(["-vf", &filter, "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        .stdout(Stdio::piped())
        .spawn()
        .map_err(|e| format!("cannot start ffmpeg (is it installed? PNG directories work without it): {e}"))?;
    let out = child.stdout.take().ok_or("no ffmpeg output")?;
    Ok(Source::Video(Video { child, out }))
}

/// A PNG as a picture: fitted into the panel with nearest-neighbour scaling, black bars around.
fn png_picture(file: &Path) -> Result<Picture, String> {
    let fail = |e: String| format!("{}: {e}", file.display());
    let bytes = emu_core::dump::read(file).map_err(|e| fail(e.to_string()))?;
    let img = fald_sim::png::decode(&bytes).map_err(|e| fail(e.0.to_string()))?;
    if img.width == 0 || img.height == 0 {
        return Err(fail("empty picture".into()));
    }
    let planes = if img.channels >= 3 { 3 } else { 1 };
    let (w, h) = if img.width * SCREEN_H >= img.height * SCREEN_W {
        (SCREEN_W, img.height * SCREEN_W / img.width)
    } else {
        (img.width * SCREEN_H / img.height, SCREEN_H)
    };
    let (left, top) = ((SCREEN_W - w) / 2, (SCREEN_H - h) / 2);
    let columns: Vec<usize> = (0..w).map(|x| x * img.width / w * img.channels).collect();
    let planes = (0..planes)
        .map(|c| {
            let mut out = vec![0_u8; SCREEN_W * SCREEN_H];
            for (y, row) in out.chunks_mut(SCREEN_W).skip(top).take(h).enumerate() {
                let start = y * img.height / h * img.width * img.channels;
                for (d, &x) in row.iter_mut().skip(left).zip(&columns) {
                    *d = img.data.get(start + x + c).copied().unwrap_or(0);
                }
            }
            Frame::from_codes(out).ok_or_else(|| fail("size".into()))
        })
        .collect::<Result<_, _>>()?;
    Ok(Picture { planes })
}

impl Source {
    /// Pictures in one pass of the source; `None` when endless or unknown.
    #[must_use]
    pub fn len(&self) -> Option<u64> {
        match self {
            Self::Square(_) | Self::Video(_) => None,
            Self::Scene(s) => Some(s.len as u64),
            Self::Png(f) => Some(f.len() as u64),
        }
    }

    /// Whether the source has no picture at all.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.len() == Some(0)
    }

    /// The picture of update `i` (a video is read in order and ignores `i`); `None` at the end of a video. Scenes and
    /// PNG directories repeat.
    ///
    /// # Errors
    /// An unreadable PNG.
    pub fn picture(&mut self, i: u64) -> Result<Option<Picture>, String> {
        let index = |n: usize| usize::try_from(i % (n.max(1) as u64)).unwrap_or(0);
        Ok(match self {
            Self::Square(s) => Some(Picture::grey(s.frame(i))),
            Self::Scene(s) => Some(Picture::grey(s.frame(index(s.len)))),
            Self::Png(files) => match files.get(index(files.len())) {
                Some(f) => Some(png_picture(f)?),
                None => None,
            },
            Self::Video(v) => {
                let mut raw = vec![0_u8; SCREEN_W * SCREEN_H * 3];
                if v.out.read_exact(&mut raw).is_err() {
                    return Ok(None);
                }
                let planes = (0..3)
                    .filter_map(|c| Frame::from_codes(raw.iter().skip(c).step_by(3).copied().collect()))
                    .collect();
                Some(Picture { planes })
            }
        })
    }
}
