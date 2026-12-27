//! The two campaigns. `blind` is today's soak: sessions of 60 random actions from boot. `guided` keeps the inputs that
//! reach new code, each with its machine state, and goes on from them. Both are measured in emulated instructions.

use crate::actions::{self, Info};
use crate::harness::{Finding, Harness};
use crate::mutate::{mutate, walk};
use crate::repro::{self, Case};
use crate::rng::Rng;
use crate::store::{State, Store, join};
use emu_session::EventState;
use serde_json::{Value, json};
use std::collections::{BTreeMap, HashSet};
use std::io::Write;
use std::path::Path;
use std::time::Instant;

const SESSION: usize = 60;
const DEPTH: usize = 160;
const POOL: usize = 4000;
const FINDINGS: usize = 24;

pub(crate) struct Options {
    pub guided: bool,
    pub seed: u64,
    pub insns: u64,
    pub seconds: u64,
}

struct Entry {
    path: Vec<Value>,
    state: State,
    events: EventState,
    picks: u32,
    new: usize,
}

struct Campaign<'a> {
    h: Harness,
    out: &'a Path,
    rng: Rng,
    store: Store,
    corpus: Vec<Entry>,
    pool: Vec<Value>,
    covered: HashSet<u32>,
    screens: HashSet<String>,
    findings: BTreeMap<String, u64>,
    cases: u64,
    insns: u64,
}

fn io(e: impl std::fmt::Display) -> String {
    e.to_string()
}

impl Campaign<'_> {
    fn restore(&mut self, at: usize) -> Result<(), String> {
        let e = self.corpus.get(at).ok_or("no such entry")?;
        self.h.server.load_state(&join(&e.state), &e.events)
    }

    fn keep(&mut self, path: Vec<Value>, new: usize) -> Result<(), String> {
        let (data, events) = self.h.server.save_state().ok_or("no machine")?;
        let state = self.store.put(&data);
        self.corpus.push(Entry { path, state, events, picks: 0, new });
        Ok(())
    }

    /// The roots: the booted machine, and the same with a source plugged in.
    fn roots(&mut self) -> Result<(), String> {
        self.covered.extend(self.h.server.executed());
        self.keep(Vec::new(), 1)?;
        let plug = actions::plugged(&self.h.info);
        for op in &plug {
            self.h.ask(op).map_err(|f| f.detail)?;
        }
        self.covered.extend(self.h.server.executed());
        self.keep(plug, 1)
    }

    /// Three at random, the one with the most finds per visit; newer ones win ties.
    fn parent(&mut self) -> usize {
        let score =
            |e: &Entry| (f64::from(u32::try_from(e.new).unwrap_or(u32::MAX)).ln_1p() + 1.0) / f64::from(e.picks + 1);
        let n = self.corpus.len();
        let mut best = self.rng.below(n);
        for _ in 0..2 {
            let other = if self.rng.percent(30) { n - 1 - self.rng.below(n.min(16)) } else { self.rng.below(n) };
            if let (Some(a), Some(b)) = (self.corpus.get(other), self.corpus.get(best))
                && score(a) > score(b)
            {
                best = other;
            }
        }
        best
    }

    fn tail(&mut self, info: &Info) -> Vec<Value> {
        let (count, root) = (1 + self.rng.below(3), self.rng.percent(4));
        let mut out = Vec::new();
        for _ in 0..if root { 20 } else { count } {
            match self.rng.below(100) {
                0..=34 if !self.pool.is_empty() => {
                    let op = self.pool.get(self.rng.below(self.pool.len())).cloned().unwrap_or_default();
                    out.extend(mutate(&mut self.rng, info, &op));
                }
                35..=39 if !self.corpus.is_empty() => {
                    let e = self.corpus.get(self.rng.below(self.corpus.len()));
                    if let Some(p) = e.map(|e| &e.path).filter(|p| !p.is_empty()) {
                        let from = self.rng.below(p.len());
                        let len = 1 + self.rng.below(4);
                        out.extend(p.iter().skip(from).take(len).cloned());
                    }
                }
                40..=49 => out.extend(walk(&mut self.rng, info)),
                _ => out.extend(actions::action(&mut self.rng, info)),
            }
        }
        out
    }

    fn found(&mut self, f: &Finding, path: Vec<Value>, liveness: bool) -> Result<(), String> {
        let key = format!("{} | {}", f.kind, f.signature);
        let count = self.findings.entry(key).or_insert(0);
        *count += 1;
        if *count > 1 || self.findings.len() > FINDINGS {
            return Ok(());
        }
        let name = format!("{:02}-{}", self.findings.len() - 1, f.kind);
        eprintln!("case {}: {} {}", self.cases, f.kind, f.signature);
        let line =
            repro::save(&mut self.h, &self.out.join("findings"), &name, Case { ops: path, liveness }, f).map_err(io)?;
        eprintln!("{line}");
        // the minimiser loaded afresh: the states of the corpus still restore onto this machine
        self.h.fresh()
    }

    /// Runs `ops` from the current state; `path` leads to it. Returns how many addresses were new, or `None` after a
    /// finding.
    fn case(
        &mut self,
        path: &mut Vec<Value>,
        ops: Vec<Value>,
        check: bool,
        keep: bool,
    ) -> Result<Option<usize>, String> {
        let start = self.h.icount();
        let mut failed = None;
        let mut ran: Vec<Value> = Vec::new();
        for op in ops {
            ran.push(op.clone());
            if let Err(f) = self.h.ask(&op) {
                failed = Some(f);
                break;
            }
        }
        path.extend(ran.iter().cloned());
        let executed = self.h.server.executed();
        let before = self.covered.len();
        self.covered.extend(executed);
        let new = self.covered.len() - before;
        // a UI state not seen before (menu, page, focus) is also worth going on from
        let screen = failed.is_none() && keep && {
            let key = self.h.screen();
            self.screens.insert(key)
        };
        let kept = failed.is_none() && keep && (new > 0 || screen);
        if kept {
            self.pool.extend(ran);
            if self.pool.len() > POOL {
                self.pool.drain(..POOL / 4);
            }
            if path.len() <= DEPTH {
                self.keep(path.clone(), new)?;
            }
        }
        // the checks come after the state is kept: the liveness one lets go of the keys and moves time on
        let checked = if failed.is_none() && check { self.h.alive().err().map(|f| (f, true)) } else { None };
        let bad = failed.map(|f| (f, false)).or(checked).or_else(|| self.h.stack_check().err().map(|f| (f, false)));
        self.insns += self.h.icount().saturating_sub(start);
        self.cases += 1;
        if let Some((f, liveness)) = bad {
            self.found(&f, path.clone(), liveness)?;
            return Ok(None);
        }
        Ok(Some(new))
    }

    fn guided(&mut self) -> Result<(), String> {
        let at = self.parent();
        self.restore(at)?;
        let mut path = self.corpus.get_mut(at).map_or_else(Vec::new, |e| {
            e.picks += 1;
            e.path.clone()
        });
        let info = self.h.info.clone();
        let ops = self.tail(&info);
        let check = self.rng.percent(12);
        self.case(&mut path, ops, check, true)?;
        Ok(())
    }

    fn blind(&mut self, budget: u64) -> Result<(), String> {
        let at = usize::from(self.rng.percent(67));
        self.restore(at)?;
        let mut path = self.corpus.get(at).map_or_else(Vec::new, |e| e.path.clone());
        let info = self.h.info.clone();
        for i in 0..SESSION {
            let ops = actions::action(&mut self.rng, &info);
            let check = i % 8 == 7 || i + 1 == SESSION;
            // a check in the middle of a blind session stays part of its path
            let live = if check { self.h.liveness_ops() } else { Vec::new() };
            if self.case(&mut path, ops, check, false)?.is_none() || self.insns >= budget {
                break;
            }
            path.extend(live);
            self.row()?;
        }
        Ok(())
    }

    fn row(&mut self) -> Result<(), String> {
        let mut f =
            std::fs::OpenOptions::new().append(true).create(true).open(self.out.join("curve.tsv")).map_err(io)?;
        writeln!(f, "{}\t{}\t{}\t{}", self.cases, self.insns, self.covered.len(), self.corpus.len()).map_err(io)
    }

    fn write(&mut self, boot: usize, started: Instant) -> Result<(), String> {
        let mut pcs: Vec<u32> = self.covered.iter().copied().collect();
        pcs.sort_unstable();
        let text: String = crate::report::addresses(&pcs);
        std::fs::write(self.out.join("cov.txt"), text).map_err(io)?;
        let paths: String =
            self.corpus.iter().map(|e| json!({"new": e.new, "ops": e.path}).to_string() + "\n").collect();
        std::fs::write(self.out.join("corpus.jsonl"), paths).map_err(io)?;
        let stats = json!({"cases": self.cases, "insns": self.insns, "covered": pcs.len(), "boot": boot,
            "corpus": self.corpus.len(), "screens": self.screens.len(), "store_mb": self.store.bytes >> 20, "seconds": started.elapsed().as_secs(),
            "findings": self.findings, "refused": self.h.refused});
        std::fs::write(self.out.join("stats.json"), format!("{stats:#}\n")).map_err(io)
    }
}

pub(crate) fn run(h: Harness, out: &Path, o: &Options) -> Result<(), String> {
    let started = Instant::now();
    let mut c = Campaign {
        h,
        out,
        rng: Rng::new(o.seed),
        store: Store::new(),
        corpus: Vec::new(),
        pool: Vec::new(),
        covered: HashSet::new(),
        screens: HashSet::new(),
        findings: BTreeMap::new(),
        cases: 0,
        insns: 0,
    };
    c.covered.extend(c.h.server.executed());
    let boot = c.covered.len();
    c.roots()?;
    let mut written = Instant::now();
    while c.insns < o.insns && started.elapsed().as_secs() < o.seconds {
        if o.guided {
            c.guided()?;
            c.row()?;
        } else {
            c.blind(o.insns)?;
        }
        if written.elapsed().as_secs() > 120 {
            c.write(boot, started)?;
            written = Instant::now();
        }
    }
    c.write(boot, started)
}
