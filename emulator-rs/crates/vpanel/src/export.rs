//! Exports: PNG frames, an animated GIF, an offline HTML player, `metrics.csv` and `provenance.txt`.

use std::fmt::Write as _;
use std::path::{Path, PathBuf};

use emu_window::frame::Frame;
use fald_sim::{gif, html, png};

use crate::session::Update;

/// Greys in the GIF palette; the rest is a 5x5x5 colour cube.
const GREYS: usize = 131;

fn palette() -> [[u8; 3]; 256] {
    let mut p = [[0_u8; 3]; 256];
    for (i, c) in p.iter_mut().enumerate() {
        *c = if i < GREYS {
            [(i * 255 / (GREYS - 1)) as u8; 3]
        } else {
            let n = i - GREYS;
            [(n / 25 * 255 / 4) as u8, (n / 5 % 5 * 255 / 4) as u8, (n % 5 * 255 / 4) as u8]
        };
    }
    p
}

fn index(px: u32) -> u8 {
    let [_, r, g, b] = px.to_be_bytes();
    if r.abs_diff(g) < 8 && g.abs_diff(b) < 8 {
        ((usize::from(g) * (GREYS - 1) + 127) / 255) as u8
    } else {
        let level = |v: u8| (usize::from(v) * 4 + 127) / 255;
        (GREYS + level(r) * 25 + level(g) * 5 + level(b)) as u8
    }
}

fn rgb_png(f: &Frame) -> Result<Vec<u8>, String> {
    let data: Vec<u8> = f.px.iter().flat_map(|p| [(p >> 16) as u8, (p >> 8) as u8, *p as u8]).collect();
    png::encode(f.w, f.h, 3, &data).ok_or_else(|| "PNG encode".to_string())
}

const PAGE: &str = r#"<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Virtual panel</title>
<style>
body{background:#111;color:#ddd;font:14px monospace;margin:1em}
img{width:100%;max-width:1600px;background:#000}
input[type=range]{width:60%}
pre{white-space:pre-wrap}
</style></head><body>
<h3>Virtual panel (simulation, not a measurement)</h3>
<img id="a" alt="input, simulated screen, halo view, LED zone duty">
<div><button id="play">pause</button> <input id="s" type="range" min="0" max="@LAST@" value="0"></div>
<pre>@NOTES@</pre>
<script>
const frames=[@FRAMES@];
const a=document.getElementById("a"),s=document.getElementById("s"),b=document.getElementById("play");
let timer=null;
function show(i){a.src="data:image/png;base64,"+frames[i];s.value=i;}
function play(){timer=setInterval(()=>show((+s.value+1)%frames.length),@MS@);b.textContent="pause";}
b.onclick=()=>{if(timer){clearInterval(timer);timer=null;b.textContent="play";}else play();};
s.oninput=()=>show(+s.value);
show(0);play();
</script></body></html>
"#;

/// Collects the sampled updates of a run and writes the files at the end.
pub struct Exporter {
    dir: PathBuf,
    every: u64,
    png_frames: bool,
    size: (usize, usize),
    gif: Vec<Vec<u8>>,
    html: Vec<String>,
    csv: String,
    count: u64,
}

fn write(path: &Path, data: &[u8]) -> Result<(), String> {
    std::fs::write(path, data).map_err(|e| format!("{}: {e}", path.display()))
}

impl Exporter {
    /// Exports to `dir`, one picture every `every` updates.
    ///
    /// # Errors
    /// The directory cannot be made.
    pub fn new(dir: &Path, every: u64, png_frames: bool) -> Result<Self, String> {
        std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
        Ok(Self {
            dir: dir.to_path_buf(),
            every: every.max(1),
            png_frames,
            size: (0, 0),
            gif: Vec::new(),
            html: Vec::new(),
            csv: "update,variant,peak_nit,white_area_nit,halo_nit,glow_share,led_drive,zone_duty\n".to_string(),
            count: 0,
        })
    }

    /// Takes one update (every update goes into the CSV, every `every`th into the pictures).
    ///
    /// # Errors
    /// A file that cannot be written.
    pub fn add(&mut self, u: &Update) -> Result<(), String> {
        for (name, m, duty) in &u.variants {
            let zones = duty.data().iter().map(i64::to_string).collect::<Vec<_>>().join(" ");
            let name = name.replace(',', " ");
            let _ = writeln!(
                self.csv,
                "{},{name},{:.2},{:.2},{:.4},{:.4},{:.4},{zones}",
                self.count, m.peak, m.white, m.halo, m.glow, m.drive
            );
        }
        if self.count.is_multiple_of(self.every) {
            self.size = (u.canvas.w, u.canvas.h);
            self.gif.push(u.canvas.px.iter().map(|&p| index(p)).collect());
            let bytes = rgb_png(&u.canvas)?;
            if self.png_frames {
                write(&self.dir.join(format!("frame_{:05}.png", self.count)), &bytes)?;
            }
            self.html.push(format!("\"{}\"", html::base64(&bytes)));
        }
        self.count += 1;
        Ok(())
    }

    /// Writes `panel.gif`, `index.html`, `last.png`, `metrics.csv` and `provenance.txt`. `slow` multiplies the frame
    /// time of the playback.
    ///
    /// # Errors
    /// Nothing to export, or a file that cannot be written.
    pub fn finish(self, notes: &[String], slow: u64) -> Result<PathBuf, String> {
        let cs = ((self.every * slow.max(1) * 100 + 30) / 60).max(2) as u16;
        let (w, h) = self.size;
        let (w, h) = (u16::try_from(w).map_err(|_| "too wide")?, u16::try_from(h).map_err(|_| "too tall")?);
        let colours = palette();
        let data = gif::encode_indexed(w, h, &self.gif, &colours, cs).ok_or("nothing to export")?;
        write(&self.dir.join("panel.gif"), &data)?;
        if let Some(last) = self.gif.last() {
            let rgb: Vec<u8> =
                last.iter().flat_map(|&i| colours.get(usize::from(i)).copied().unwrap_or_default()).collect();
            let bytes = png::encode(self.size.0, self.size.1, 3, &rgb).ok_or("PNG encode")?;
            write(&self.dir.join("last.png"), &bytes)?;
        }
        let safe: String = notes.join("\n").replace('&', "&amp;").replace('<', "&lt;");
        let page = PAGE
            .replace("@LAST@", &self.html.len().saturating_sub(1).to_string())
            .replace("@MS@", &(u64::from(cs) * 10).to_string())
            .replace("@NOTES@", &safe)
            .replace("@FRAMES@", &self.html.join(","));
        write(&self.dir.join("index.html"), page.as_bytes())?;
        write(&self.dir.join("metrics.csv"), self.csv.as_bytes())?;
        write(&self.dir.join("provenance.txt"), (notes.join("\n") + "\n").as_bytes())?;
        Ok(self.dir)
    }
}
