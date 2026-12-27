//! Baseline, then every case on a pool of threads (a machine lives on one thread).

use crate::cases::{Case, Seen, all};
use crate::loader::{self, Images};
use crate::obs::{Obs, diff};
use crate::perturb::Change;
use crate::scenario::{World, stock};
use anyhow::{Context, Result};
use emu_machine::Machine;
use serde_json::{Value, json};
use std::collections::{BTreeMap, VecDeque};
use std::io::Write;
use std::path::Path;
use std::sync::Mutex;
use std::sync::atomic::Ordering::SeqCst;
use std::time::Instant;

struct Base {
    stock: Obs,
    loader: Obs,
    seen: Seen,
}

fn note(seen: &mut Seen, m: &Machine) {
    seen.unwritten.extend(m.read_before_write());
    for (a, u) in m.register_log() {
        let e = seen.uses.entry(a).or_insert((0, 0, u.first_pc));
        (e.0, e.1) = (e.0 + u.reads, e.1 + u.writes);
    }
}

fn baseline(world: &World, images: &Images) -> Result<Base> {
    let mut seen = Seen::default();
    let a = stock(world, &Change::None, Some(&mut |m| note(&mut seen, m)))?;
    let b = loader::run(world, images, &Change::None, Some(&mut |m| note(&mut seen, m)))?;
    anyhow::ensure!(
        a.state
            .iter()
            .filter(|s| s.0.ends_with("result"))
            .all(|s| matches!(s.1.as_str(), "main loop" | "ran" | "CRC loop")),
        "the baseline does not run: {:?}",
        a.state
    );
    anyhow::ensure!(
        b.state.iter().filter(|s| s.0.ends_with("result")).all(|s| matches!(s.1.as_str(), "ran" | "CRC loop")),
        "the loader baseline does not run: {:?}",
        b.state
    );
    world.boot_limit.store(a.boot_icount * 2, SeqCst);
    Ok(Base { stock: a, loader: b, seen })
}

pub(crate) fn inventory(world: &World, out: &Path) -> Result<()> {
    let images = Images::new(world)?;
    let start = Instant::now();
    let base = baseline(world, &images)?;
    let secs = start.elapsed().as_secs_f64();
    let again = baseline(world, &images)?;
    let own = std::collections::BTreeSet::new();
    let cases = all(&base.seen)?;
    let members: usize = cases.iter().map(|c| c.members.len()).sum();
    let doc = json!({
        "seconds_per_case": secs,
        "boot_icount": base.stock.boot_icount, "stock_state": base.stock.state, "stock_icount": base.stock.icount,
        "loader_state": base.loader.state, "loader_icount": base.loader.icount,
        "eeprom": base.stock.eeprom, "flash": base.stock.flash, "loader_flash": base.loader.flash,
        "repeat_stock": diff(&base.stock, &again.stock, &own), "repeat_loader": diff(&base.loader, &again.loader, &own),
        "unwritten": base.seen.unwritten.iter().map(|a| {
            let u = base.seen.uses.get(a);
            json!([format!("{a:#010x}"), u.map(|u| u.0), u.map(|u| format!("{:#x}", u.2)), u.map(|u| u.1)])
        }).collect::<Vec<_>>(),
        "registers_used": base.seen.uses.len(),
        "cases": cases.len(), "members": members,
    });
    std::fs::write(out, serde_json::to_string_pretty(&doc)?)?;
    Ok(())
}

fn one(world: &World, images: &Images, base: &Base, case: &Case) -> Value {
    let start = Instant::now();
    let own = case.addresses();
    let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| -> Result<Value> {
        let a = stock(world, &case.change, None)?;
        let b = loader::run(world, images, &case.change, None)?;
        Ok(json!({"stock": diff(&base.stock, &a, &own), "loader": diff(&base.loader, &b, &own)}))
    }));
    let mut v = match result {
        Ok(Ok(v)) => v,
        Ok(Err(e)) => json!({"error": e.to_string()}),
        Err(_) => json!({"error": "panic"}),
    };
    if let Some(o) = v.as_object_mut() {
        o.insert("id".into(), json!(case.id));
        o.insert("addresses".into(), json!(own.iter().take(64).map(|a| format!("{a:#010x}")).collect::<Vec<_>>()));
        o.insert("count".into(), json!(own.len()));
        o.insert("secs".into(), json!(start.elapsed().as_secs_f64()));
    }
    v
}

fn effect(v: &Value) -> bool {
    // Register-write differences alone are reported but not narrowed down: they are mostly read-modify-write echoes.
    v.get("error").is_some()
        || ["stock", "loader"].iter().any(|k| {
            let class = v.get(*k).and_then(|x| x.get("class")).and_then(Value::as_str);
            !matches!(class, Some("none" | "registers"))
        })
}

/// All cases; with a filter exactly the named ones, at any depth, and no narrowing.
fn select(top: Vec<Case>, filter: &str) -> VecDeque<Case> {
    let wanted: Vec<&str> = filter.split(',').filter(|f| !f.is_empty()).collect();
    if wanted.is_empty() {
        return top.into_iter().collect();
    }
    let mut every = Vec::new();
    flatten(&top, &mut every);
    every
        .into_iter()
        .filter(|c| wanted.contains(&c.id.as_str()))
        .map(|c| Case { members: Vec::new(), ..c.clone() })
        .collect()
}

pub(crate) fn run(world: &World, out: &Path, jobs: usize, filter: &str) -> Result<()> {
    let images = Images::new(world)?;
    let base = baseline(world, &images)?;
    let cases = select(all(&base.seen)?, filter);
    eprintln!("{} cases queued", cases.len());
    // A rerun on the same output file goes on where it stopped.
    let done: BTreeMap<String, Value> = std::fs::read_to_string(out)
        .unwrap_or_default()
        .lines()
        .filter_map(|l| serde_json::from_str::<Value>(l).ok())
        .filter_map(|v| v.get("id").and_then(Value::as_str).map(str::to_owned).map(|id| (id, v)))
        .collect();
    let queue = Mutex::new(cases);
    let file = Mutex::new(std::fs::OpenOptions::new().create(true).append(true).open(out)?);
    let busy = std::sync::atomic::AtomicUsize::new(0);
    std::thread::scope(|scope| {
        let workers: Vec<_> = (0..jobs.max(1))
            .map(|_| {
                scope.spawn(|| -> Result<()> {
                    loop {
                        let next = {
                            let mut q = queue.lock().map_err(|_| anyhow::anyhow!("queue"))?;
                            let next = q.pop_front();
                            if next.is_some() {
                                busy.fetch_add(1, SeqCst);
                            }
                            next
                        };
                        let Some(case) = next else {
                            // A group still running may add its members.
                            if busy.load(SeqCst) == 0 {
                                return Ok(());
                            }
                            std::thread::sleep(std::time::Duration::from_millis(200));
                            continue;
                        };
                        let v = if let Some(v) = done.get(&case.id) {
                            v.clone()
                        } else {
                            let v = one(world, &images, &base, &case);
                            writeln!(file.lock().map_err(|_| anyhow::anyhow!("file"))?, "{v}")?;
                            v
                        };
                        if effect(&v) {
                            queue.lock().map_err(|_| anyhow::anyhow!("queue"))?.extend(case.members);
                        }
                        busy.fetch_sub(1, SeqCst);
                    }
                })
            })
            .collect();
        workers.into_iter().try_for_each(|w| w.join().map_err(|_| anyhow::anyhow!("worker died"))?).context("sweep")
    })
}

fn flatten<'a>(cases: &'a [Case], out: &mut Vec<&'a Case>) {
    for c in cases {
        out.push(c);
        flatten(&c.members, out);
    }
}

/// The stage 2 verdict of the good and the stale-CRC image under every case.
pub(crate) fn crc(world: &World, out: &Path, jobs: usize) -> Result<()> {
    let images = Images::new(world)?;
    let base = baseline(world, &images)?;
    let cases = all(&base.seen)?;
    let mut every = Vec::new();
    flatten(&cases, &mut every);
    let file = Mutex::new(std::fs::File::create(out)?);
    let next = std::sync::atomic::AtomicUsize::new(0);
    std::thread::scope(|scope| {
        for _ in 0..jobs.max(1) {
            scope.spawn(|| {
                while let Some(case) = every.get(next.fetch_add(1, SeqCst)) {
                    let (good, stale) = crate::loader::crc_verdicts(world, &images, &case.change)
                        .unwrap_or_else(|e| (e.to_string(), e.to_string()));
                    if let Ok(mut f) = file.lock() {
                        let _ = writeln!(f, "{}", json!({"id": case.id, "good": good, "stale": stale}));
                    }
                }
            });
        }
    });
    Ok(())
}
