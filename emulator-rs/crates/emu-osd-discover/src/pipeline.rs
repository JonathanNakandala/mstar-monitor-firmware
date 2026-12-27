//! The staged run: static candidates, the probed key walk, and the choice that becomes the candidate map. `choose` is pure
//! (it works on the probe's results) so the grading rules are tested without a machine.

use crate::choose::{Probed, ProbedShow, choose, choose_static, layout_hint};
use crate::code::Code;
use crate::feature::{draw_candidates, show_candidates};
use crate::mapout::Candidate;
use crate::parts::{self, Part};
use crate::probe::Probe;
use crate::roles::{draw_roles, show_roles};
use crate::sink::{Sink, SinkWatch};
use crate::uistate::{self, UiCand, Watch};
use crate::walk::{self, At, Phase, Plan};
use std::collections::{BTreeMap, BTreeSet};

/// Knobs.
#[derive(Clone, Debug)]
pub struct Options {
    /// Board id (default: detect from the image).
    pub board: Option<String>,
    /// Draw candidates to hook.
    pub draw_top: usize,
    /// `ShowWindow` candidates to hook.
    pub show_top: usize,
    /// Samples kept per function.
    pub samples: usize,
    /// The code range decoded.
    pub code: (u32, u32),
    /// Run the key walk (off: static stage only).
    pub walk: bool,
    /// Boot for real with unknown registers latched (learn mode) instead of stopping on them.
    pub learn: bool,
}

impl Default for Options {
    fn default() -> Self {
        Self {
            board: None,
            draw_top: 40,
            show_top: 30,
            samples: 300,
            code: (0x20_0000, 0x50_0000),
            walk: true,
            learn: false,
        }
    }
}

/// Everything one run found.
#[derive(Clone, Debug)]
pub struct Outcome {
    /// Board id.
    pub board: String,
    /// How the machine was booted.
    pub note: String,
    /// Instructions decoded and functions found.
    pub size: (usize, usize),
    /// The partition scan.
    pub parts: Result<Vec<Part>, String>,
    /// Draw candidates, probed.
    pub draw: Vec<Probed>,
    /// `ShowWindow` candidates, probed.
    pub show: Vec<ProbedShow>,
    /// UI state byte candidates.
    pub ui: Vec<UiCand>,
    /// Registers written with the keys and not while idle.
    pub sinks: Vec<Sink>,
    /// The walk's phases.
    pub phases: Vec<Phase>,
    /// Why the walk ended early or did not run.
    pub walk_error: Option<String>,
    /// Per kind: calls and a layout hint from the first record bytes.
    pub kinds: Vec<(u32, usize, String)>,
    /// The chosen map.
    pub candidate: Candidate,
    /// The plan that was run.
    pub plan: Option<Plan>,
    /// The first samples of every probed function that ran (arguments and the bytes behind them), for a human follow-up.
    pub samples: BTreeMap<u32, Vec<crate::probe::Sample>>,
    /// Walk run with unknown registers latched instead of fatal.
    pub learn: bool,
}

/// Runs all stages on an image.
///
/// # Errors
/// A text: the board or boot failed, or the code range could not be read.
pub fn discover(flash: &[u8], o: &Options) -> Result<Outcome, String> {
    let mut b = walk::boot(flash, o.board.as_deref(), o.learn)?;
    let parts = parts::scan(flash);
    let bytes = uistate::read_region(&b.machine, o.code.0, o.code.1);
    let code = Code::new(crate::code::linear(o.code.0, &bytes));
    let mut draw = draw_candidates(&code, o.draw_top, 6);
    let mut show = show_candidates(&code, o.show_top, 5);
    draw.retain(|c| c.score > 0);
    show.retain(|c| c.score > 0);
    let size = (code.ins.len(), code.funcs.len());
    let mut out = Outcome {
        board: b.board.clone(),
        note: b.note.clone(),
        size,
        parts,
        draw: vec![],
        show: vec![],
        ui: vec![],
        sinks: vec![],
        phases: vec![],
        walk_error: None,
        kinds: vec![],
        candidate: Candidate::unknown(&b.board, "the key walk did not run"),
        plan: None,
        samples: BTreeMap::new(),
        learn: o.learn,
    };
    if !o.walk || !b.main_loop {
        let why = if b.main_loop {
            "walk switched off"
        } else {
            "the board has no main-loop hook: the application cannot be walked (static stage only)"
        };
        out.walk_error = Some(why.to_owned());
        out.candidate = choose_static(&b.board, &draw, &show, why);
        out.draw =
            draw.into_iter().map(|cand| Probed { cand, calls: 0, roles: None, by_phase: BTreeMap::new() }).collect();
        out.show = show.into_iter().map(|cand| ProbedShow { cand, calls: 0, roles: None }).collect();
        return Ok(out);
    }
    let pcs: Vec<u32> = draw.iter().chain(&show).map(|c| c.pc).collect::<BTreeSet<_>>().into_iter().collect();
    let probe = Probe::install(&mut b.machine, &pcs, o.samples);
    let plan = Plan::for_board(&b.machine);
    let phases = plan.phases();
    let mut watch = Watch::new(uistate::REGION.0);
    let mut sinks = SinkWatch::default();
    SinkWatch::start(&mut b.machine);
    let ph = phases.clone();
    let res = walk::run(&mut b.machine, &plan, &mut |m, i, at| {
        probe.set_phase(i);
        sinks.feed(m, &ph, i, at);
        if at != At::Start {
            watch.feed(&uistate::read_region(m, uistate::REGION.0, uistate::REGION.1), &ph, i, at);
        }
    });
    out.walk_error = res.err();
    probe.remove(&mut b.machine);
    let stats = probe.stats();
    let class = |p: u32| phases.get(p as usize).and_then(|x| (x.label != "settle").then_some(x.key));
    let calls = |pc: u32| stats.get(&pc).map_or(0, |s| s.calls);
    out.draw = draw
        .into_iter()
        .map(|cand| {
            let s = stats.get(&cand.pc);
            Probed {
                calls: calls(cand.pc),
                roles: s.and_then(|s| draw_roles(s, cand.args.loads, &class)),
                by_phase: s.map(|s| s.by_phase.clone()).unwrap_or_default(),
                cand,
            }
        })
        .collect();
    out.show = show
        .into_iter()
        .map(|cand| ProbedShow {
            calls: calls(cand.pc),
            roles: stats.get(&cand.pc).and_then(|s| show_roles(s, &class)),
            cand,
        })
        .collect();
    out.ui = watch.rank(&phases, &code.data_refs(uistate::REGION.0, uistate::REGION.1), 8);
    out.sinks = sinks.rank(&code, 10);
    out.samples = stats
        .iter()
        .filter(|(_, s)| s.calls > 0)
        .map(|(pc, s)| (*pc, s.samples.iter().take(8).cloned().collect()))
        .collect();
    out.candidate = choose(&b.board, &out.draw, &out.show, &out.ui, &phases, &stats);
    if let (Some(pc), Some(r)) = (out.candidate.draw_pc.value, out.candidate.kind_reg.value) {
        let s = stats.get(&pc);
        let kinds: BTreeSet<u32> = s.map(|s| s.samples.iter().map(|x| x.args[r - 3]).collect()).unwrap_or_default();
        let rr = out.candidate.record_reg.value.map_or(1, |v| v - 3);
        for k in kinds {
            let recs: Vec<&[u8]> = s
                .iter()
                .flat_map(|s| s.samples.iter())
                .filter(|x| x.args[r - 3] == k)
                .filter_map(|x| x.mem[rr].as_deref())
                .collect();
            let n = s.map_or(0, |s| s.samples.iter().filter(|x| x.args[r - 3] == k).count());
            out.kinds.push((k, n, layout_hint(&recs)));
        }
    }
    if plan.keys.is_empty() {
        out.walk_error = Some(
            "the board profile has no key_press events: nothing to press, so the static ranking stands alone".into(),
        );
        let (d, s): (Vec<_>, Vec<_>) =
            (out.draw.iter().map(|p| p.cand.clone()).collect(), out.show.iter().map(|p| p.cand.clone()).collect());
        out.candidate = choose_static(&b.board, &d, &s, "no key events in the profile");
    }
    out.phases = phases;
    out.plan = Some(plan);
    Ok(out)
}
