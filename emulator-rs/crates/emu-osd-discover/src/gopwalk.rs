//! The second family's run: static ranking (`gop`), read-only hooks on the best candidates during the key walk, and the
//! choice of the fields from what the hooks saw. Records kept: the geometry setter's four arguments and the 16 bytes behind
//! each one that points into RAM, the register writer's device/register/value/mask for the 0x1f bank, the focus setter's
//! item index and entry. Nothing from a resource partition is read; the entries are the firmware's own menu tables in RAM.

use crate::code::Code;
use crate::gop::{self, GopCand, GopStatic};
use crate::uistate::{self, UiCand, Watch};
use crate::walk::{self, At, Phase, Plan};
use crate::{Found, Grade};
use emu_aeon_exec::{CpuMemory, HookAction};
use emu_core::Addr;
use emu_machine::Machine;
use std::cell::{Cell, RefCell};
use std::collections::BTreeSet;
use std::rc::Rc;

/// One call of a hooked function.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Call {
    /// Walk phase index.
    pub phase: u32,
    /// Function entry.
    pub pc: u32,
    /// r3 to r6 at the entry.
    pub args: [u32; 4],
    /// 16 bytes behind each argument that points into RAM.
    pub mem: [Option<Vec<u8>>; 4],
}

impl Call {
    /// The half word `i` behind argument `k`.
    #[must_use]
    pub fn half(&self, k: usize, i: usize) -> Option<i32> {
        let b = self.mem.get(k)?.as_deref()?;
        b.get(2 * i..2 * i + 2).map(|p| i32::from(u16::from_le_bytes([p[0], p[1]])))
    }

    /// Argument `k` read as (left, right, top, bottom), when it is a plausible one (right past left, bottom past top, inside 8192).
    #[must_use]
    pub fn ltrb(&self, k: usize) -> Option<[i32; 4]> {
        let r = [self.half(k, 0)?, self.half(k, 1)?, self.half(k, 2)?, self.half(k, 3)?];
        (r[1] > r[0] && r[3] > r[2] && r.iter().all(|v| (0..=8192).contains(v))).then_some(r)
    }
}

/// Everything the second family's run found.
#[derive(Clone, Debug)]
pub struct GopOutcome {
    /// Board id.
    pub board: String,
    /// How the machine was booted.
    pub note: String,
    /// The static ranking.
    pub stat: GopStatic,
    /// Calls per hooked function, in order.
    pub calls: Vec<Call>,
    /// The walk's phases and plan.
    pub phases: Vec<Phase>,
    /// Why the walk ended early.
    pub walk_error: Option<String>,
    /// Geometry setter, register writer, focus setter.
    pub geom: Found<u32>,
    /// Register writer.
    pub regw: Found<u32>,
    /// Focus setter.
    pub focus: Found<u32>,
    /// Rectangle, kind (window type) and context argument registers of the geometry setter.
    pub regs: Found<[usize; 3]>,
    /// UI state byte.
    pub ui_state: Found<u32>,
    /// Focus byte (the UI byte plus one when the focus setter reads both).
    pub focus_byte: Found<u32>,
    /// Smallest standard canvas holding the largest rectangle.
    pub canvas: Found<(u32, u32)>,
    /// UI byte candidates.
    pub ui: Vec<UiCand>,
}

type Log = Rc<RefCell<Vec<Call>>>;

fn peek(mem: &mut dyn CpuMemory, v: u32) -> Option<Vec<u8>> {
    if !(0x1000..0x0800_0000).contains(&v) {
        return None;
    }
    let mut b = vec![0u8; 16];
    mem.fetch(Addr::new(v), &mut b).ok().map(|()| b)
}

fn hook(m: &mut Machine, pc: u32, phase: &Rc<Cell<u32>>, log: &Log) {
    if m.has_hook(pc) {
        return;
    }
    let (ph, l) = (phase.clone(), log.clone());
    m.cpu.add_hook(
        pc,
        Box::new(move |c, mem| {
            let args = [c.r[3], c.r[4], c.r[5], c.r[6]];
            l.borrow_mut().push(Call { phase: ph.get(), pc, args, mem: args.map(|a| peek(mem, a)) });
            Ok(HookAction::Run)
        }),
    );
}

const SIZES: [(u32, u32); 6] = [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440), (3840, 2160), (5120, 2880)];

/// Boots (from the cache), decodes and says which rule family the image's OSD code belongs to.
///
/// # Errors
/// A text: the board or boot failed.
pub fn detect_family(flash: &[u8], board: Option<&str>, learn: bool) -> Result<gop::Family, String> {
    let b = walk::boot(flash, board, learn)?;
    let bytes = uistate::read_region(&b.machine, 0x20_0000, 0x50_0000);
    let code = Code::new(crate::code::linear(0x20_0000, &bytes));
    let dell = crate::feature::draw_candidates(&code, 1, 1).first().map_or(0, |c| c.score);
    Ok(gop::detect(&gop::scan(&code, 8), dell))
}

/// Runs the static ranking, the walk and the choice on an image.
///
/// # Errors
/// A text: the board or boot failed.
pub fn run(flash: &[u8], board: Option<&str>, learn: bool, top: usize) -> Result<GopOutcome, String> {
    let mut b = walk::boot(flash, board, learn)?;
    let bytes = uistate::read_region(&b.machine, 0x20_0000, 0x50_0000);
    let code = Code::new(crate::code::linear(0x20_0000, &bytes));
    let stat = gop::scan(&code, top);
    let mut out = GopOutcome {
        board: b.board.clone(),
        note: b.note.clone(),
        stat: stat.clone(),
        calls: vec![],
        phases: vec![],
        walk_error: None,
        geom: Found::unknown("no candidate"),
        regw: Found::unknown("no candidate"),
        focus: Found::unknown("no candidate"),
        regs: Found::unknown("not run"),
        ui_state: Found::unknown("not run"),
        focus_byte: Found::unknown("not run"),
        canvas: Found::unknown("not run"),
        ui: vec![],
    };
    if !b.main_loop {
        out.walk_error = Some("the board has no main-loop hook: static stage only".into());
        return Ok(finish_static(out));
    }
    let (phase, log): (Rc<Cell<u32>>, Log) = (Rc::default(), Rc::default());
    for c in stat.geom.iter().chain(&stat.regw).chain(&stat.focus) {
        hook(&mut b.machine, c.pc, &phase, &log);
    }
    let plan = Plan::for_board(&b.machine);
    let phases = plan.phases();
    let mut watch = Watch::new(uistate::REGION.0);
    let ph = phases.clone();
    let res = walk::run(&mut b.machine, &plan, &mut |m, i, at| {
        phase.set(i);
        if at != At::Start {
            watch.feed(&uistate::read_region(m, uistate::REGION.0, uistate::REGION.1), &ph, i, at);
        }
    });
    out.walk_error = res.err();
    out.calls.clone_from(&log.borrow());
    out.ui = watch.rank(&phases, &code.data_refs(uistate::REGION.0, uistate::REGION.1), 8);
    out.phases = phases;
    choose(&mut out, &code);
    Ok(out)
}

fn finish_static(mut o: GopOutcome) -> GopOutcome {
    let pick = |v: &[GopCand], min: u32| v.first().filter(|c| c.score >= min).map(|c| c.pc);
    if let Some(pc) = pick(&o.stat.geom, 9) {
        o.geom = Found::new(pc, Grade::I, "static rules only (no walk)");
    }
    if let Some(pc) = pick(&o.stat.regw, 7) {
        o.regw = Found::new(pc, Grade::I, "static rules only (no walk)");
    }
    if let Some(pc) = pick(&o.stat.focus, 9) {
        o.focus = Found::new(pc, Grade::I, "static rules only (no walk)");
    }
    o
}

/// Calls of `pc`: all, in key phases, in idle phases.
fn counts(o: &GopOutcome, pc: u32) -> (usize, usize, usize) {
    let key = |p: u32| o.phases.get(p as usize).is_some_and(|x| x.key);
    let all: Vec<&Call> = o.calls.iter().filter(|c| c.pc == pc).collect();
    let k = all.iter().filter(|c| key(c.phase)).count();
    let idle =
        all.iter().filter(|c| o.phases.get(c.phase as usize).is_some_and(|x| !x.key && x.label != "settle")).count();
    (all.len(), k, idle)
}

fn choose(o: &mut GopOutcome, code: &Code) {
    // Geometry setter: a rectangle-like record behind one argument in at least 3 of 4 calls that carry one, calls only with keys.
    let mut best: Vec<(f64, usize, u32, usize)> = vec![];
    for c in &o.stat.geom {
        let calls: Vec<&Call> = o.calls.iter().filter(|x| x.pc == c.pc).collect();
        let (n, key, idle) = counts(o, c.pc);
        if n < 4 || idle > 0 || key == 0 {
            continue;
        }
        let share = |k: usize| calls.iter().filter(|x| x.ltrb(k).is_some()).count() as f64 / n as f64;
        if let Some((k, s)) = (0..4).map(|k| (k, share(k))).max_by(|a, b| a.1.total_cmp(&b.1)).filter(|x| x.1 >= 0.5) {
            best.push((s, n, c.pc, k + 3));
        }
    }
    best.sort_by(|a, b| b.0.total_cmp(&a.0).then(b.1.cmp(&a.1)).then(a.2.cmp(&b.2)));
    if let Some(&(s, n, pc, rect)) = best.first() {
        let calls: Vec<&Call> = o.calls.iter().filter(|x| x.pc == pc).collect();
        let kind = (3..=6).filter(|&r| r != rect).find(|&r| {
            let v: BTreeSet<u32> = calls.iter().map(|x| x.args[r - 3]).collect();
            (2..=8).contains(&v.len()) && v.iter().all(|&x| x < 16)
        });
        let ctx = (3..=6).filter(|&r| r != rect && Some(r) != kind).find(|&r| {
            calls.iter().map(|x| x.args[r - 3]).collect::<BTreeSet<_>>().len() == 1 && calls[0].args[r - 3] >= 0x1000
        });
        let unique = best.get(1).is_none_or(|b| b.0 < s || b.1 < n);
        let g = if unique { Grade::C } else { Grade::I };
        o.geom = Found::new(
            pc,
            g,
            format!(
                "{n} calls, none while idle, {:.0}% carry a (left, right, top, bottom) record behind r{rect}",
                s * 100.0
            ),
        );
        if let (Some(k), Some(c)) = (kind, ctx) {
            o.regs = Found::new(
                [rect, k, c],
                g,
                format!("rectangle r{rect}, window type r{k} (few small values), context r{c} (one pointer)"),
            );
        }
        let ext = calls.iter().filter_map(|x| x.ltrb(rect - 3)).fold((0, 0), |a, r| (a.0.max(r[1]), a.1.max(r[3])));
        if let Some(sz) = SIZES.iter().find(|s| s.0 as i32 >= ext.0 && s.1 as i32 >= ext.1) {
            o.canvas = Found::new(
                *sz,
                Grade::I,
                format!(
                    "smallest standard plane holding the largest right/bottom edges seen ({}, {}); the panel size is not read",
                    ext.0, ext.1
                ),
            );
        }
    }
    // Register writer: the hooked candidate called most often with a plausible bank-0x1f register in r4.
    let w = o.stat.regw.iter().map(|c| (counts(o, c.pc).0, c.pc)).filter(|x| x.0 > 0).max();
    if let Some((n, pc)) = w {
        let hits = o.calls.iter().filter(|c| c.pc == pc && (c.args[1] & 0xff00) == 0x1f00).count();
        let g = if hits > 0 { Grade::C } else { Grade::I };
        o.regw = Found::new(
            pc,
            g,
            format!("{n} calls, {hits} to the 0x1f bank (device in r3, register in r4, value r5, mask r6)"),
        );
    }
    // UI byte and focus.
    if let Some(u) = o.ui.first() {
        o.ui_state = Found::new(
            u.addr,
            Grade::I,
            format!("changes in {} key phases, values {:x?}, {} code references", u.phases.len(), u.values, u.xrefs),
        );
        let f = o
            .stat
            .focus
            .iter()
            .filter(|c| counts(o, c.pc).0 > 0)
            .max_by_key(|c| (counts(o, c.pc).0 > 3, c.score, c.callers));
        if let Some(f) = f {
            let n = counts(o, f.pc).0;
            o.focus = Found::new(
                f.pc,
                Grade::I,
                format!(
                    "{n} calls with an index and a 0x30-byte entry; static score {}; the first of {} ranked",
                    f.score,
                    o.stat.focus.len()
                ),
            );
            let body: Vec<_> =
                code.funcs.iter().find(|x| x.start == f.pc).map(|x| code.body(x).to_vec()).unwrap_or_default();
            let refs = Code::new(body).data_refs(uistate::REGION.0, uistate::REGION.1);
            if refs.contains_key(&u.addr) && refs.contains_key(&(u.addr + 1)) {
                o.focus_byte =
                    Found::new(u.addr + 1, Grade::I, "read next to the UI byte by the focus setter".to_string());
            }
        }
    }
}
