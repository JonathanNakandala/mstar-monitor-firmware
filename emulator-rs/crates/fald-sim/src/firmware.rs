//! Emulator-in-the-loop: the Dell firmware's six FALD stages run on the statistics of a scene and are compared with the
//! `fald-core` port, frame by frame and bit for bit.
//!
//! std only. The firmware runs in the Rust emulator behind its C ABI, which std-only safe Rust cannot call (the crate
//! forbids `unsafe`, and the emulator crates would be a new dependency), so the runner is a Python driver,
//! `simulators/fald_sim/firmware_runner.py`. This module writes its
//! input (per-frame zone statistics), starts it in parallel shards, parses the stage results and the settings it read
//! back from the machine, and checks every stage against the port. Offline; nothing here talks to a monitor.

use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicUsize, Ordering};

use fald_core::stages::{
    apply_curve, apply_strength, blend, led_byte, led_copy, led_duty, spatial_blur, spatial_rings,
};
use fald_core::{Curve, Dimmer, Firmware, Grid, Params, Spatial, TemporalFilter, patterns, scenarios, video};

/// The stages compared, in the order of `ld_frame_routine`.
pub const STAGES: [&str; 6] = ["blend", "spatial", "temporal", "strength", "curve", "led"];
mod wire;
use wire::{parse_output, parse_params, shard_inputs};

const RUNNER: &str = "fald_sim.firmware_runner";

/// The statistics of one frame: per-zone average and maximum (bytes), as the hardware block delivers them.
#[derive(Clone, Debug)]
pub struct Case {
    /// Scene name (the temporal state restarts at each new name).
    pub scene: String,
    /// Position in the scene's frame sequence (lead-in frames included).
    pub index: usize,
    /// Zone averages.
    pub avg: Grid,
    /// Zone maxima.
    pub peak: Grid,
}

/// The repository root (three levels above this crate).
#[must_use]
pub fn repo() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

/// The statistics of every frame of a scene (`still_X`, `scn_X`, `vid_X` or a bare name); lead-in frames are
/// repeated copies of frame 0, as in `run::simulate`. `None` for an unknown name.
#[must_use]
pub fn cases(name: &str) -> Option<Vec<Case>> {
    let (prefix, bare) =
        name.split_once('_').filter(|(p, _)| ["still", "scn", "vid"].contains(p)).unwrap_or(("", name));
    let allowed = |p: &str| prefix.is_empty() || prefix == p;
    let make = |index: usize, f: &fald_core::Frame| {
        let (avg, peak) = f.block_stats();
        Case { scene: name.to_string(), index, avg, peak }
    };
    if allowed("still")
        && let Some(f) = patterns::still(bare)
    {
        return Some(vec![make(0, &f)]);
    }
    let scene = if allowed("scn") { scenarios::scene(bare) } else { None }
        .or_else(|| if allowed("vid") { video::scene(bare) } else { None })?;
    let first = make(0, &scene.frame(0));
    let mut out: Vec<Case> = (0..scene.lead_in).map(|i| Case { index: i, ..first.clone() }).collect();
    out.extend((0..scene.len).map(|i| make(scene.lead_in + i, &scene.frame(i))));
    Some(out)
}

/// How the runner is started.
#[derive(Clone, Debug)]
pub struct Options {
    /// Parallel runner processes (each boots its own machine).
    pub shards: usize,
    /// A mstarfw patch (`.toml`) applied in memory to the booted copy.
    pub patch: Option<PathBuf>,
    /// `2E:3E`, 0 = average .. 8 = maximum.
    pub blend: i64,
    /// Argument of the firmware's strength setter (`None` = the runner's default).
    pub strength: Option<i64>,
}

impl Default for Options {
    fn default() -> Self {
        Self { shards: 4, patch: None, blend: 0, strength: None }
    }
}

fn runner(extra: &[String]) -> Command {
    let mut c = Command::new("poetry");
    c.current_dir(repo()).env("PYTHONPATH", "simulators").args(["run", "python", "-m", RUNNER]).args(extra);
    c
}

/// Why the runner cannot run here (no Dell dump, no poetry, no usable Rust library), `None` when it can.
#[must_use]
pub fn unavailable() -> Option<String> {
    match runner(&["--check".into()]).stdout(Stdio::null()).output() {
        Err(e) => Some(format!("cannot start poetry: {e}")),
        Ok(o) if o.status.success() => None,
        Ok(o) => Some(String::from_utf8_lossy(&o.stderr).lines().last().unwrap_or("runner failed").trim().to_string()),
    }
}

/// What the firmware produced for a run.
#[derive(Debug)]
pub struct Run {
    /// Settings read back from the machine (curve table included).
    pub params: Params,
    /// Per frame (scene, index): the six stage maps as flat vectors.
    pub frames: BTreeMap<(String, usize), Vec<Vec<i64>>>,
    /// Updates per second of one runner process, per shard.
    pub shard_rates: Vec<f64>,
    /// Updates per second of all shards together (total updates over the slowest shard's time).
    pub rate: f64,
    /// Firmware instructions per update (mean over shards).
    pub instructions: u64,
}

/// Run the firmware on `cases` (grouped by scene, in order).
///
/// # Errors
/// If the runner cannot start, exits with an error, or writes output that does not parse.
pub fn run(cases: &[Case], o: &Options) -> Result<Run, String> {
    static RUNS: AtomicUsize = AtomicUsize::new(0);
    let dir = std::env::temp_dir().join(format!(
        "fald_sim_firmware_{}_{}",
        std::process::id(),
        RUNS.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let mut children = Vec::new();
    for (k, text) in shard_inputs(cases, o.shards.clamp(1, cases.len().max(1))).iter().enumerate() {
        let (input, output) = (dir.join(format!("in{k}.tsv")), dir.join(format!("out{k}.tsv")));
        std::fs::write(&input, text).map_err(|e| e.to_string())?;
        let mut args = vec![
            "--inputs".into(),
            input.display().to_string(),
            "--out".into(),
            output.display().to_string(),
            "--blend".into(),
            o.blend.to_string(),
        ];
        if let Some(p) = &o.patch {
            args.extend(["--patch".into(), p.display().to_string()]);
        }
        if let Some(s) = o.strength {
            args.extend(["--strength".into(), s.to_string()]);
        }
        children.push((
            runner(&args).stdout(Stdio::null()).stderr(Stdio::piped()).spawn().map_err(|e| e.to_string())?,
            output,
        ));
    }
    let mut run =
        Run { params: Params::default(), frames: BTreeMap::new(), shard_rates: Vec::new(), rate: 0.0, instructions: 0 };
    let (mut seconds, mut updates, mut insns, mut parsed) = (0.0_f64, 0.0_f64, 0.0_f64, false);
    for (child, output) in children {
        let done = child.wait_with_output().map_err(|e| e.to_string())?;
        if !done.status.success() {
            return Err(format!(
                "runner failed: {}",
                String::from_utf8_lossy(&done.stderr).lines().last().unwrap_or("")
            ));
        }
        let (params, curve, [n, secs, rate, per]) =
            parse_output(&std::fs::read_to_string(&output).map_err(|e| e.to_string())?, &mut run);
        if !parsed {
            (run.params, parsed) = (parse_params(&params, curve), true);
        }
        (seconds, updates, insns) = (seconds.max(secs), updates + n, insns + per);
        run.shard_rates.push(rate);
    }
    let _ = std::fs::remove_dir_all(&dir);
    run.rate = updates / seconds.max(1e-9);
    run.instructions = (insns / run.shard_rates.len().max(1) as f64) as u64;
    Ok(run)
}

/// Frames and mismatching frames of one scene, per stage, and against the whole `Dimmer` chain.
#[derive(Clone, Debug, Default)]
pub struct SceneResult {
    /// Frames compared.
    pub frames: usize,
    /// Frames whose stage map differs from the port, per stage.
    pub bad: [usize; 6],
    /// Frames where the firmware's LED bytes differ from `Dimmer::frame` (`duty >> 4`).
    pub dimmer_bad: usize,
}

/// Compare every stage of every frame with the port (a fresh temporal filter and `Dimmer` per scene).
#[must_use]
pub fn compare(cases: &[Case], run: &Run) -> BTreeMap<String, SceneResult> {
    let p = &run.params;
    let table = match &p.output_curve {
        Curve::Table(t) => Some(t.as_slice()),
        Curve::Index(_) => None,
    };
    let mut out: BTreeMap<String, SceneResult> = BTreeMap::new();
    let mut state: Option<(String, TemporalFilter, Dimmer)> = None;
    for c in cases {
        if state.as_ref().is_none_or(|(n, ..)| *n != c.scene) {
            state = Some((c.scene.clone(), TemporalFilter::new(), Dimmer::new(Firmware::default(), p.clone())));
        }
        let Some((_, temporal, dimmer)) = state.as_mut() else { continue };
        let z1 = blend(&c.avg, &c.peak, p.blend);
        let z2 = match p.spatial {
            Spatial::Blur => spatial_blur(&z1, &p.weights),
            Spatial::Rings => spatial_rings(&z1, &p.weights),
            Spatial::None => z1.clone(),
        };
        let z3 = temporal.step(&z2, p);
        let z4 = apply_strength(&z3, p.strength, p.min_clamp);
        let z5 = apply_curve(&z4, table);
        let z6 = led_byte(&led_duty(&led_copy(&z5, p.global_strength, p.flat), p).0);
        let want = [z1, z2, z3, z4, z5, z6];
        let r = out.entry(c.scene.clone()).or_default();
        r.frames += 1;
        let Some(got) = run.frames.get(&(c.scene.clone(), c.index)) else {
            r.bad = r.bad.map(|b| b + 1);
            continue;
        };
        for (k, w) in want.iter().enumerate() {
            r.bad[k] += usize::from(got.get(k).map(Vec::as_slice) != Some(w.data()));
        }
        let chain = led_byte(&dimmer.frame(&c.avg, &c.peak).0);
        r.dimmer_bad += usize::from(got.get(5).map(Vec::as_slice) != Some(chain.data()));
    }
    out
}

/// A text table of the comparison and the throughput.
#[must_use]
pub fn report(results: &BTreeMap<String, SceneResult>, run: &Run) -> String {
    let mut s = format!("{:<22}{:>7}  {}  dimmer\n", "scene", "frames", STAGES.map(|n| format!("{n:>8}")).join(" "));
    for (name, r) in results {
        let _ = writeln!(
            s,
            "{name:<22}{:>7}  {}  {:>6}",
            r.frames,
            r.bad.map(|b| format!("{b:>8}")).join(" "),
            r.dimmer_bad
        );
    }
    let total: usize = results.values().map(|r| r.frames).sum();
    let _ = write!(
        s,
        "{total} updates; {:.0} updates/s all shards, per shard {:?}; {} instructions/update",
        run.rate,
        run.shard_rates.iter().map(|r| r.round()).collect::<Vec<_>>(),
        run.instructions
    );
    s
}
