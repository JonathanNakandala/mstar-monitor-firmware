//! `emu source list|explain|check|lower` and the schedule behind `emu run --source`. Emulator only: a source file
//! is lowered to the board's existing events; nothing here talks to a device.

use crate::errors::usage;
use crate::load::read_file;
use clap::{Args, Subcommand};
use emu_machine::events::Schedule;
use emu_machine::{Board, Machine};
use emu_source::{Clock, SourceFile, SourceMap, embedded_map_ids, lower_events, rows_at};
use emu_window::side::source_map;
use std::path::{Path, PathBuf};

/// `emu source`.
#[derive(Args, Debug)]
pub struct SourceArgs {
    /// What to do.
    #[command(subcommand)]
    pub command: SourceCommand,
}

/// The `emu source` verbs.
#[derive(Subcommand, Debug)]
pub enum SourceCommand {
    /// Show the devices, signals and times in a file. Without a file: which boards, picture sizes and EDIDs can be
    /// used.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    List {
        /// The source file (`emu.source/1`, `emulator-rs/docs/source.md`).
        file: Option<PathBuf>,
    },
    /// Go through a file step by step: what the firmware is told, and what has no effect on this board.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Explain {
        /// The source file (`emu.source/1`, `emulator-rs/docs/source.md`).
        file: PathBuf,
    },
    /// Check a file and name the first mistake (exit status 2).
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Check {
        /// The source file (`emu.source/1`, `emulator-rs/docs/source.md`).
        file: PathBuf,
    },
    /// Print what an EDID says and whether it is valid. Serial numbers and names are left out.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Edid {
        /// A built-in, made-up EDID (`emu source list`).
        #[arg(long, conflicts_with = "file")]
        preset: Option<String>,
        /// An EDID file, 128 bytes a block.
        file: Option<PathBuf>,
        /// Also read it back through this input (`dp1`, `hdmi2`), as a computer would.
        #[arg(long)]
        port: Option<String>,
        /// With `--port`: read only this block (repeatable).
        #[arg(long = "blocks", requires = "port")]
        blocks: Vec<u8>,
    },
    /// Print a file as the board events it turns into, the format of `--events`.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Lower {
        /// The source file (`emu.source/1`, `emulator-rs/docs/source.md`).
        file: PathBuf,
        /// With `--port`: print the register values the input answers at this time instead.
        #[arg(long, requires = "port")]
        at: Option<u64>,
        /// The input for `--at`, such as `dp1`.
        #[arg(long)]
        port: Option<String>,
        /// Count time in instructions, not ticks.
        #[arg(long)]
        insns: bool,
    },
}

pub(crate) fn load(path: &Path) -> anyhow::Result<SourceFile> {
    let text = String::from_utf8(read_file(path)?).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    SourceFile::parse(&text).map_err(|e| usage(format!("{}: {e}", path.display())))
}

fn map_of(board: &str) -> anyhow::Result<SourceMap> {
    map_for(&crate::board::by_name(board)?)
}

fn map_for(profile: &Board) -> anyhow::Result<SourceMap> {
    let board = &profile.id;
    let found = source_map(profile).map_err(|e| usage(format!("source map of {board}: {e}")))?;
    found.ok_or_else(|| {
        usage(format!("board {board:?} has no source map (boards with one: {})", embedded_map_ids().join(", ")))
    })
}

/// The `emu.events/1` schedule of a source file for the machine's board (`emu run --source`). Warnings go to stderr.
pub fn schedule(m: &Machine, path: &Path) -> anyhow::Result<Schedule> {
    let file = load(path)?;
    // The machine's own board knows its folder; a file for another board is refused below, with its name.
    let map = if file.board == m.board().id { map_for(m.board())? } else { map_of(&file.board)? };
    let lowered = lower_events(&file, &map).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    for w in &lowered.warnings {
        eprintln!("source: {w}");
    }
    let parsed = Schedule::parse(&lowered.events_json(&map.board), &m.board().id, &m.board().events)
        .map_err(|e| usage(format!("{}: {e}", path.display())))?;
    // The lowered rows follow the refused-span list too (the reviewed list is the exception).
    emu_machine::events::check_lowered_schedule(&m.board().id, &parsed)
        .map_err(|e| usage(format!("{}: {e}", path.display())))?;
    Ok(parsed)
}

/// Runs the command.
pub fn run(a: &SourceArgs) -> anyhow::Result<u8> {
    match &a.command {
        SourceCommand::List { file: None } => list_all(),
        SourceCommand::List { file: Some(f) } => load(f).map(|f| list_file(&f)),
        SourceCommand::Explain { file } => explain(&load(file)?, file),
        SourceCommand::Check { file } => check(&load(file)?, file),
        SourceCommand::Edid { preset, file, port, blocks } => {
            crate::source_edid::run(preset.as_deref(), file.as_deref(), port.as_deref(), blocks)
        }
        SourceCommand::Lower { file, at, port, insns } => lower(&load(file)?, file, *at, port.as_deref(), *insns),
    }
    .map(|()| 0)
}

fn list_all() -> anyhow::Result<()> {
    for id in embedded_map_ids() {
        let m = map_of(id)?;
        let ports: Vec<String> = m.ports.iter().map(|(n, p)| format!("{n} {}", p.status.word())).collect();
        println!("source map {id}: {}", ports.join(", "));
    }
    println!("timings cta: {:?}", emu_source::cta_vics());
    let dmt: Vec<String> = emu_source::dmt_ids().iter().map(|i| format!("{i:#x}")).collect();
    println!("timings dmt: {}", dmt.join(", "));
    println!("edid presets (synthetic): {}", emu_source::preset_names().join(", "));
    Ok(())
}

fn list_file(f: &SourceFile) {
    println!("board {}  allow_writes {}", f.board, f.allow_writes);
    for (port, dev) in &f.ports {
        let d = f.devices.get(dev);
        println!(
            "port {port}: device {dev} ({} {})",
            d.map_or("?", |d| d.kind.as_str()),
            d.map_or("?", |d| d.link.word())
        );
    }
    for (name, s) in &f.signals {
        let t = &s.timing;
        println!(
            "signal {name}: {} {}x{} {:.3} Hz {} {} bit, protected flag {}",
            t.name,
            t.hactive,
            t.vactive,
            t.refresh_hz(),
            s.format.word(),
            s.depth,
            s.protected
        );
    }
    for e in f.timeline.entries() {
        println!("at {} {}: {}", e.at, e.clock.word(), describe(&e.action));
    }
    f.warnings.iter().for_each(|w| println!("warning {w}"));
}

fn describe(a: &emu_source::Action) -> String {
    let port = a.port().map_or(String::new(), |p| format!(" {p}"));
    format!("{}{port}{}", a.verb(), detail(a))
}

fn detail(a: &emu_source::Action) -> String {
    use emu_source::Action::{Audio, Ddc, EdidChange, HostRead, Hotplug, Mode, Plug, Usb, VrrRate};
    match a {
        Plug { signal, .. } | Mode { signal, .. } => format!(" signal {signal}"),
        Hotplug { gap, .. } => format!(" gap {gap}"),
        EdidChange { preset, .. } => format!(" preset {preset}"),
        HostRead { blocks, .. } => format!(" blocks {blocks:?}"),
        Ddc { payload, .. } => format!(" payload {payload:02x?}"),
        Usb { host, attach } => format!(" host {host} {}", if *attach { "attach" } else { "detach" }),
        Audio { audio, .. } => format!(" {:?}", audio.kind),
        VrrRate { hz, .. } => format!(" {hz} Hz"),
        _ => String::new(),
    }
}

fn explain(f: &SourceFile, path: &Path) -> anyhow::Result<()> {
    let map = map_of(&f.board)?;
    println!("{}: board {} (source map: {} ports)", path.display(), map.board, map.ports.len());
    for e in f.timeline.resolved() {
        println!("  {:>8} {}  {}", e.at, e.clock.word(), describe(&e.action));
    }
    match lower_events(f, &map) {
        Ok(l) => {
            for p in &l.events {
                println!("  post {:?} at {} {}  [{}]", p.event, p.at, p.clock.word(), p.from);
            }
            l.warnings.iter().for_each(|w| println!("  no effect: {w}"));
        }
        Err(e) => println!("  not attachable with `emu run --source`: {e}"),
    }
    for (name, port) in &map.ports {
        let label = port.label.as_ref().map(|l| format!(" (the firmware's {l})")).unwrap_or_default();
        println!("  port {name}{label}: {} [{}]", port.status.word(), port.reads);
    }
    Ok(())
}

fn check(f: &SourceFile, path: &Path) -> anyhow::Result<()> {
    let map = map_of(&f.board)?;
    let l = lower_events(f, &map).map_err(|e| usage(format!("{}: {e}", path.display())))?;
    for w in f.warnings.iter().chain(&l.warnings) {
        println!("warning {w}");
    }
    println!(
        "{}: ok, {} timeline entries, {} board events to post on {}",
        path.display(),
        f.timeline.entries().len(),
        l.events.len(),
        map.board
    );
    for p in &l.events {
        println!("  {:>8} {}  {}", p.at, p.clock.word(), p.event);
    }
    Ok(())
}

fn lower(f: &SourceFile, path: &Path, at: Option<u64>, port: Option<&str>, insns: bool) -> anyhow::Result<()> {
    let map = map_of(&f.board)?;
    let fail = |e: emu_source::SourceError| usage(format!("{}: {e}", path.display()));
    let (Some(at), Some(port)) = (at, port) else {
        let l = lower_events(f, &map).map_err(fail)?;
        l.warnings.iter().for_each(|w| eprintln!("source: {w}"));
        println!("{}", l.events_json(&map.board));
        return Ok(());
    };
    let clock = if insns { Clock::Insns } else { Clock::Ticks };
    let rows = rows_at(f, &map, port, clock, at).map_err(fail)?;
    if rows.is_empty() {
        println!("port {port} serves no rows at {at} {} (unplugged, or the map has no rows for it)", clock.word());
    }
    for r in rows {
        println!("{:#010x} {:#04x} {:?} {}", r.address, r.value, r.tag, r.what);
    }
    Ok(())
}
