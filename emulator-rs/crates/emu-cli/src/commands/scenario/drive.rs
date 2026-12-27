//! Booting, attaching the rows, running in chunks and collecting the report.

use super::boot::{Boot, boot};
use super::explain;
use super::observe;
use super::report::{Group, Report, StopInfo};
use crate::cli_scenario::RunOptions;
use crate::errors::usage;
use crate::exec::stop;
use crate::{load, record};
use emu_bus::{Kind, StrictTable};
use emu_core::EmuError;
use emu_devices::inputsignal::displayport_4k60;
use emu_devices::scenario::{Options, Scenario, Spec};
use emu_machine::{Machine, Session, registers_path};
use std::collections::BTreeMap;

/// Ticks between two looks at the UI state.
const CHUNK: u32 = 250;

fn is_dp_row(id: &str) -> bool {
    id.starts_with("dp_") || id.starts_with("source_switch")
}

fn check_rows(spec: &Spec, rows: &[&str]) -> anyhow::Result<()> {
    for id in rows {
        if spec.scenario(id).is_none() {
            let known: Vec<&str> = spec.scenarios.iter().map(|s| s.id.as_str()).collect();
            return Err(usage(format!("unknown row {id:?}; rows: {}", known.join(", "))));
        }
    }
    Ok(())
}

/// Runs the rows on one machine; `default_ticks` applies when `--ticks` is absent. Exit 1 (with the report) on a stop.
pub fn run(rows: &[&str], opts: &RunOptions, default_ticks: u32) -> anyhow::Result<u8> {
    let spec = Spec::embedded().map_err(|e| usage(format!("spec: {e}")))?;
    check_rows(&spec, rows)?;
    if opts.rx > 1 {
        return Err(usage("--rx is 0 (HDMI 1) or 1 (HDMI 2)"));
    }
    let dp = rows.iter().any(|r| is_dp_row(r));
    let default_source = if dp { 0 } else { u8::try_from(opts.rx + 1).unwrap_or(1) };
    let booted = boot(opts, default_source)?;
    let ticks = opts.ticks.unwrap_or(default_ticks);
    let report = attach_and_run(&spec, rows, opts, &booted, ticks, dp)?;
    if opts.json {
        println!("{}", report.json());
    } else {
        for line in report.text(opts.log) {
            println!("{line}");
        }
    }
    Ok(u8::from(report.stop.is_some()))
}

fn attach_and_run(
    spec: &Spec,
    rows: &[&str],
    opts: &RunOptions,
    booted: &Boot,
    ticks: u32,
    dp: bool,
) -> anyhow::Result<Report> {
    let mut m = load::machine_with(&opts.image(), opts.learn, Some(&booted.eeprom))?;
    m.restore(&booted.snapshot).map_err(|e| stop(&m, e))?;
    let mut session = Session::attach(&mut m, true).map_err(|e| stop(&m, e))?;
    if dp {
        m.attach_signal(&displayport_4k60());
    }
    let options = Options { rx: opts.rx, level_event: !opts.one_shot_event, ..Options::default() };
    let scenario = Scenario::new(spec, rows, &options).map_err(|e| usage(format!("{e}")))?;
    let plan_rows = scenario.plan().rows.clone();
    let ignored = scenario.plan().ignored.clone();
    m.attach_scenario(scenario);
    if let Some(path) = &opts.events {
        let schedule = crate::events_file::load(&m, path)?;
        crate::events_file::attach(&mut m, &schedule)?;
    }
    let mut ui = vec![(0, observe::ui_state(&m))];
    let mut failure: Option<EmuError> = None;
    let mut elapsed = 0;
    while elapsed < ticks {
        if let Err(e) = session.run(&mut m, CHUNK.min(ticks - elapsed)) {
            failure = Some(e);
            break;
        }
        elapsed = session.elapsed(&mut m).unwrap_or(ticks);
        let state = observe::ui_state(&m);
        if ui.last().map(|l| l.1) != Some(state) {
            ui.push((elapsed, state));
        }
    }
    for line in crate::events_file::fired_lines(&m.events_fired()) {
        eprintln!("{line}");
    }
    if m.events_pending() > 0 {
        eprintln!("note: {} scheduled events were not reached before the run ended", m.events_pending());
    }
    let ticks_run = session.elapsed(&mut m).unwrap_or(elapsed);
    session.close(&mut m);
    let stop_info = failure.map(|e| stop_info(spec, &e));
    collect(
        spec,
        opts,
        &mut m,
        Collected { requested: rows, plan_rows, ignored, booted, ticks, ticks_run, ui, stop_info },
    )
}

fn stop_info(spec: &Spec, e: &EmuError) -> StopInfo {
    let addr = match e {
        EmuError::UnknownRegister(a) => Some(a.get()),
        _ => None,
    };
    StopInfo { message: e.to_string(), addr, spec: addr.map(|a| explain::entries(spec, a)).unwrap_or_default() }
}

struct Collected<'a> {
    requested: &'a [&'a str],
    plan_rows: Vec<String>,
    ignored: Vec<String>,
    booted: &'a Boot,
    ticks: u32,
    ticks_run: u32,
    ui: Vec<(u32, u8)>,
    stop_info: Option<StopInfo>,
}

fn collect(spec: &Spec, opts: &RunOptions, m: &mut Machine, c: Collected<'_>) -> anyhow::Result<Report> {
    let table_path = match &opts.registers {
        Some(p) => p.clone(),
        None => registers_path().ok_or_else(|| usage("registers.json not found"))?,
    };
    let table = StrictTable::load_file(&table_path).map_err(|e| usage(format!("{}: {e}", table_path.display())))?;
    let owned: std::collections::BTreeSet<u32> =
        m.scenario().map(|s| s.borrow().owned().into_iter().collect()).unwrap_or_default();
    let used = m.registers_used();
    let unlisted = used
        .iter()
        .filter(|(a, (r, w))| {
            !owned.contains(a)
                && ((*r && !table.allows(**a, Kind::Read, 0)) || (*w && !table.allows(**a, Kind::Write, 0)))
        })
        .map(|(a, (r, w))| (*a, *r, *w))
        .collect();
    let never_read = m.scenario().map_or(0, |s| s.borrow().never_read().len());
    let digest = record::hex(&emu_machine::digest(&m.state_fields_with(true, true)));
    Ok(Report {
        spec_version: spec.version.clone(),
        requested: c.requested.iter().map(|s| (*s).to_owned()).collect(),
        rows: c.plan_rows,
        ignored: c.ignored,
        mode: if opts.learn { "learn" } else { "strict" },
        rx: opts.rx,
        source: c.booted.source,
        ticks_requested: c.ticks,
        ticks_run: c.ticks_run,
        stop: c.stop_info,
        ui: c.ui,
        ports: observe::ports(m),
        hdmi: observe::hdmi(m),
        used,
        unlisted,
        groups: groups(m),
        never_read,
        pc: m.cpu.pc,
        icount: m.cpu.icount,
        digest,
    })
}

/// The scenario log folded to one group per spec register, row and status.
fn groups(m: &Machine) -> Vec<Group> {
    let mut by: BTreeMap<(String, String, String), Group> = BTreeMap::new();
    for served in m.scenario_log().values() {
        let tag = format!("{:?}", served.origin.tag);
        let key = (served.origin.register.clone(), served.origin.row.clone(), served.status.to_owned());
        let g = by.entry(key).or_insert_with(|| Group {
            register: served.origin.register.clone(),
            row: served.origin.row.clone(),
            tag,
            status: served.status.to_owned(),
            bytes: 0,
            reads: 0,
            writes: 0,
        });
        g.bytes += 1;
        g.reads += served.reads;
        g.writes += served.writes;
    }
    by.into_values().collect()
}
