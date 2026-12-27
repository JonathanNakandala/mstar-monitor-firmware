//! `emu compare <a> <b>`: name the state fields that differ between two records.
//!
//! Each file is one JSON record or JSON lines. A file with one record gives it; from a file
//! with several, the record whose icount equals the other's (`b` against the last of `a` when both are long). DRAM is compared only if both records hold it.

use crate::cli::CompareArgs;
use crate::errors::usage;
use emu_testkit::{StateReader, StateRecord};
use std::path::Path;

fn read(path: &Path) -> anyhow::Result<StateReader> {
    StateReader::open(path).map_err(|e| usage(format!("{}: {e}", path.display())))
}

/// `(last record, how many records)`, streamed.
fn last(path: &Path) -> anyhow::Result<(StateRecord, usize)> {
    let (mut keep, mut n) = (None, 0);
    for rec in read(path)? {
        keep = Some(rec.map_err(|e| usage(format!("{}: {e}", path.display())))?);
        n += 1;
    }
    keep.map(|k| (k, n)).ok_or_else(|| usage(format!("{} has no records", path.display())))
}

fn find(path: &Path, icount: u64) -> anyhow::Result<Option<StateRecord>> {
    for rec in read(path)? {
        let rec = rec.map_err(|e| usage(format!("{}: {e}", path.display())))?;
        if rec.fields.icount == icount {
            return Ok(Some(rec));
        }
    }
    Ok(None)
}

/// The two records to compare, or an explanation.
fn pair(a: &Path, b: &Path) -> anyhow::Result<Result<(StateRecord, StateRecord), String>> {
    let (la, na) = last(a)?;
    let (lb, nb) = last(b)?;
    let missing = |p: &Path, icount: u64| format!("{} has no record at icount {icount}", p.display());
    if na == 1 && nb == 1 {
        return Ok(Ok((la, lb)));
    }
    if nb == 1 {
        return Ok(find(a, lb.fields.icount)?.map(|ra| (ra, lb.clone())).ok_or_else(|| missing(a, lb.fields.icount)));
    }
    Ok(find(b, la.fields.icount)?.map(|rb| (la.clone(), rb)).ok_or_else(|| missing(b, la.fields.icount)))
}

/// Names of the differing fields (`dram` only when both sides hold a DRAM digest).
pub fn differences(a: &StateRecord, b: &StateRecord) -> Vec<&'static str> {
    let (mut fa, mut fb) = (a.fields.clone(), b.fields.clone());
    if !(a.dram_known && b.dram_known) {
        fa.dram_sha256 = [0; 32];
        fb.dram_sha256 = [0; 32];
    }
    let mut names = fa.diff(&fb);
    for (name, differs) in
        [("next_event", a.next_event != b.next_event), ("xip", a.xip != b.xip), ("phase", a.phase != b.phase)]
    {
        if differs {
            names.push(name);
        }
    }
    names
}

/// Runs the command: 0 equal, 1 differ or no matching record.
pub fn run(args: &CompareArgs) -> anyhow::Result<u8> {
    let (a, b) = match pair(&args.a, &args.b)? {
        Ok(p) => p,
        Err(why) => {
            println!("no comparison: {why}");
            return Ok(1);
        }
    };
    let names = differences(&a, &b);
    let dram = if a.dram_known && b.dram_known { "dram compared" } else { "dram not compared" };
    if names.is_empty() {
        println!("equal at icount {} pc {:#010x} ({dram})", a.fields.icount, a.fields.pc);
        return Ok(0);
    }
    println!("differ at icount {} / {}: {} ({dram})", a.fields.icount, b.fields.icount, names.join(", "));
    Ok(1)
}
