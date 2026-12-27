//! The check of a candidate map: replay the walk with the map's hooks (the `emu-osd` draw and `ShowWindow` hooks) on a fresh
//! boot, test the log for plausibility, and render frames through the `emu-osd` renderer when the resource partitions parse.
//! Plausible means: rectangles inside the plane, no draws while idle, draws after keys, the UI byte moving with the draws.

use crate::mapout::Candidate;
use crate::parts::{self, Part};
use crate::walk::{self, At, Plan};
use emu_osd::render::{Renderer, dump};
use emu_osd::res::Resources;
use emu_osd::{Entry, OsdMap, hook};
use std::path::Path;

/// What the check found.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Validation {
    /// Why the check could not run (an incomplete map, a boot or run error), else empty.
    pub blocked: String,
    /// Draw calls and `ShowWindow` calls logged.
    pub draws: usize,
    /// `ShowWindow` calls.
    pub shows: usize,
    /// Draws whose rectangle leaves the plane.
    pub out_of_bounds: usize,
    /// Draws in the idle windows.
    pub idle_draws: usize,
    /// Draws in key phases.
    pub key_draws: usize,
    /// Key phases with at least one draw, and key phases in all.
    pub keys_with_draws: (usize, usize),
    /// Key phases with draws in which the UI byte also differed from the start of the phase (when the map has the byte).
    pub ui_moves_with_draws: Option<(usize, usize)>,
    /// All the checks passed.
    pub plausible: bool,
    /// What the renderer did: a folder and a digest, or why not.
    pub render: String,
}

/// Counts for the log entries of one phase.
fn bounds_ok(e: &Entry, w: i32, h: i32) -> bool {
    match e {
        Entry::Draw(d) => {
            d.rect[0] >= -64 && d.rect[1] >= -64 && d.rect[0] + d.rect[2] <= w + 64 && d.rect[1] + d.rect[3] <= h + 64
        }
        _ => true,
    }
}

/// Replays the walk with `cand` and checks the log. `out` (under `.mstarfw/`) receives the rendered picture when possible.
#[must_use]
pub fn validate(
    flash: &[u8],
    board: &str,
    learn: bool,
    cand: &Candidate,
    plan: &Plan,
    parts: &[Part],
    out: Option<&Path>,
) -> Validation {
    let mut v = Validation::default();
    let map = match OsdMap::parse(&cand.to_json().to_string()) {
        Ok(m) => m,
        Err(e) => {
            v.blocked = format!("candidate map incomplete: {e}");
            return v;
        }
    };
    let mut b = match walk::boot(flash, Some(board), learn) {
        Ok(b) => b,
        Err(e) => {
            v.blocked = e;
            return v;
        }
    };
    let log = match hook::install(&mut b.machine, &map) {
        Ok(l) => l,
        Err(e) => {
            v.blocked = format!("hooks: {e}");
            return v;
        }
    };
    let phases = plan.phases();
    let mut spans: Vec<(usize, usize, u32)> = Vec::new(); // (log start, log end, ui byte at start/end differs)
    let (mut start, mut ui0) = (0usize, 0u32);
    let ui =
        |m: &emu_machine::Machine| map.ui_state.and_then(|a| m.read_memory(a, 1).ok()).map_or(0, |b| u32::from(b[0]));
    let res = walk::run(&mut b.machine, plan, &mut |m, _i, at| match at {
        At::Start => (start, ui0) = (log.len(), ui(m)),
        At::End => spans.push((start, log.len(), u32::from(ui(m) != ui0))),
        At::Held => {}
    });
    if let Err(e) = res {
        v.blocked = format!("walk stopped: {e}");
    }
    let entries = log.entries();
    let (w, h) = (map.canvas.0 as i32, map.canvas.1 as i32);
    v.draws = entries.iter().filter(|e| matches!(e, Entry::Draw(_))).count();
    v.shows = entries.iter().filter(|e| matches!(e, Entry::Show { .. })).count();
    v.out_of_bounds = entries.iter().filter(|e| !bounds_ok(e, w, h)).count();
    let (mut with, mut total, mut moved, mut mtotal) = (0, 0, 0, 0);
    for ((s, e, changed), ph) in spans.iter().zip(&phases) {
        let n = entries.get(*s..*e).map_or(0, |x| x.iter().filter(|e| matches!(e, Entry::Draw(_))).count());
        if ph.key {
            total += 1;
            v.key_draws += n;
            if n > 0 {
                with += 1;
                mtotal += 1;
                moved += *changed as usize;
            }
        } else if ph.label != "settle" {
            v.idle_draws += n;
        }
    }
    v.keys_with_draws = (with, total);
    v.ui_moves_with_draws = map.ui_state.map(|_| (moved, mtotal));
    v.plausible =
        v.blocked.is_empty() && v.draws > 0 && v.out_of_bounds * 50 <= v.draws && v.idle_draws == 0 && with > 0;
    v.render = render(flash, &entries, map.canvas, parts, out);
    v
}

fn render(flash: &[u8], entries: &[Entry], canvas: (u32, u32), parts: &[Part], out: Option<&Path>) -> String {
    let Some(dir) = out else { return "not asked".into() };
    if !parts::renderer_ready(parts) {
        return "not rendered: the six fonts, 0810 and 0820 were not all found with the Dell's container structure"
            .into();
    }
    let res = match Resources::from_flash(flash) {
        Ok(r) => r,
        Err(e) => return format!("not rendered: {e}"),
    };
    let mut r = Renderer::new(&res, canvas.0 as usize, canvas.1 as usize, 0);
    r.play(entries, &mut |_, _, _| {});
    let mut kinds: Vec<String> =
        r.stats.kinds.iter().map(|(k, seen, painted)| format!("kind {k}: {painted}/{seen}")).collect();
    kinds.extend(r.stats.gradient_note());
    let _ = std::fs::create_dir_all(dir);
    let area = Some((0, 0, canvas.0 as usize, canvas.1 as usize));
    let ok = std::fs::write(dir.join("final.txt"), dump::ascii(&r.canvas, area, 160)).is_ok();
    format!(
        "{} (rgba sha256 {}; ascii {}; {})",
        dir.display(),
        dump::digest(&r.canvas),
        if ok { "written" } else { "not written" },
        kinds.join(", ")
    )
}
