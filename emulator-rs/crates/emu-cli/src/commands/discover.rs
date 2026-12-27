//! `emu discover`: find the register reads a boot needs a model for, classify them, propose rows and hook candidates.
//! Prints what the run means first (`emu_discover::summarize`), the details with `--verbose`. Nothing is applied unless `--apply` is given, and then only to the `--overlay` file (never to a shipped table).

use crate::cli::Image;
use crate::errors::usage;
use crate::{board, load};
use clap::Args;
use emu_bus::StrictTable;
use emu_core::EmuError;
use emu_discover::{
    Config, Limits, Options, Overlay, Report, Stop, compare_hooks, compare_rows, discover, next_poll_stop, number,
    summarize, summary_json, summary_text,
};
use std::fmt::Write as _;
use std::path::PathBuf;

mod next;
mod refuse;

/// `emu discover`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only the files given with `--out`, `--export-registers` and, with `--apply`, `--overlay`."
)]
pub struct DiscoverArgs {
    /// The firmware file.
    pub flash: PathBuf,
    /// Board profile: `auto` finds it from the file, or give an id (`emu board list`) or a profile file. For a
    /// firmware nobody has added yet, use the file that `mstarfw board new` makes.
    #[arg(long, default_value = "auto", value_name = "ID|FILE|auto")]
    pub board: String,
    /// Run at most this many instructions.
    #[arg(long, default_value_t = 2_000_000)]
    pub steps: u64,
    /// Stop when the program has read the same unknown register this often in one place: it is waiting for an
    /// answer.
    #[arg(long, default_value_t = 3000)]
    pub poll_stop: u64,
    /// With `--rounds`: when nothing more can be applied and the program still waits, try again with ten times
    /// `--poll-stop`, up to this number. 0: do not.
    #[arg(long, default_value_t = 4_000_000, value_name = "N")]
    pub poll_stop_max: u64,
    /// Start without the board's own register table.
    #[arg(long)]
    pub no_table: bool,
    /// Start from this register table instead of the board's own.
    #[arg(long, value_name = "FILE", conflicts_with = "no_table")]
    pub registers: Option<PathBuf>,
    /// Your file of accepted register answers. It is read in addition to the table, and `--apply` adds to it. It
    /// need not exist yet.
    #[arg(long, value_name = "FILE")]
    pub overlay: Option<PathBuf>,
    /// Accept proposals and add them to the `--overlay` file: `all`, `safe` (those that need no review) or ids such
    /// as `P0001,P0003`.
    #[arg(long, value_name = "all|safe|IDS", requires = "overlay")]
    pub apply: Option<String>,
    /// With `--apply`: run and accept again, up to this many times, until nothing new is found.
    #[arg(long, default_value_t = 1, requires = "apply", value_name = "N")]
    pub rounds: u32,
    /// Write the proposals as JSON to this file.
    #[arg(long, value_name = "FILE")]
    pub out: Option<PathBuf>,
    /// Write the accepted answers as a table for `--registers` to this file.
    #[arg(long, value_name = "FILE", requires = "overlay")]
    pub export_registers: Option<PathBuf>,
    /// Take answers from the tables of these boards (ids, comma separated), or `none`. Default: all other boards.
    #[arg(long, value_name = "IDS|none")]
    pub borrow_from: Option<String>,
    /// Compare the proposals with this finished table, to judge how good they are.
    #[arg(long, value_name = "FILE")]
    pub compare_table: Option<PathBuf>,
    /// Also list every register without an answer, the proposals and the loops.
    #[arg(long)]
    pub verbose: bool,
}

fn image(a: &DiscoverArgs) -> Image {
    Image {
        flash: a.flash.clone(),
        registers: None,
        patch: None,
        eeprom: None,
        eeprom_blank: false,
        settings: None,
        board: a.board.clone(),
        require_board: false,
    }
}

fn select(report: &Report, how: &str) -> Vec<usize> {
    let ids: Vec<&str> = how.split(',').collect();
    report
        .proposals
        .iter()
        .enumerate()
        .filter(|(_, p)| match how {
            "all" => true,
            "safe" => !p.needs_review,
            _ => ids.contains(&p.id.as_str()),
        })
        .map(|(i, _)| i)
        .collect()
}

/// Applies the selected proposals to the overlay and records the round in its history (an applying round, or one that
/// stopped on a poll; D9). Returns the applied ids.
fn apply_round(overlay: &mut Overlay, report: &Report, how: &str, poll_stop: u64) -> Vec<String> {
    let mut applied = Vec::new();
    for i in select(report, how) {
        if let Some(p) = report.proposals.get(i).filter(|p| overlay.add(p)) {
            applied.push(p.id.clone());
        }
    }
    let stalled = matches!(report.run.end, emu_discover::End::PollBlocked { .. });
    if !applied.is_empty() || stalled {
        overlay.history.push(emu_discover::History {
            instructions: report.run.icount,
            end: format!("{:?}", report.run.end),
            applied: applied.clone(),
            poll_stop,
        });
    }
    applied
}

/// What a round left in the overlay.
fn applied_line(overlay: &Overlay, applied: usize, path: &std::path::Path) -> String {
    let open = overlay.rows.iter().filter(|r| r.grade == 'U').count();
    format!(
        "applied {applied} proposal(s) to {} ({} rows now, {open} unmodelled grade U; {} history entries)\n",
        path.display(),
        overlay.rows.len(),
        overlay.history.len()
    )
}

/// The options of the run.
fn options(a: &DiscoverArgs) -> anyhow::Result<Options> {
    let start_table =
        a.registers.as_deref().map(StrictTable::load_file).transpose().map_err(|e| usage(e.to_string()))?;
    let borrow_from = match a.borrow_from.as_deref() {
        Some("none") => Some(Vec::new()),
        Some(list) => Some(list.split(',').map(str::to_owned).collect()),
        None => None,
    };
    Ok(Options {
        cfg: Config { steps: a.steps, poll_stop: a.poll_stop },
        use_board_table: !a.no_table,
        borrow_from,
        skip_boards: Vec::new(),
        start_table,
    })
}

/// Runs the command.
pub fn run(a: &DiscoverArgs) -> anyhow::Result<u8> {
    let flash = load::read_file(&a.flash)?;
    if a.board == "auto"
        && let Some(text) = refuse::unknown_file(&a.flash, &flash)?
    {
        eprint!("{text}");
        return Ok(2);
    }
    let board = board::resolve(&image(a), &flash)?;
    let overlay_path = a.overlay.as_deref();
    let mut overlay =
        overlay_path.map_or_else(|| Ok(Overlay::default()), Overlay::load).map_err(|e| usage(e.to_string()))?;
    let mut opts = options(a)?;
    let rounds = a.rounds.max(1);
    let (mut details, mut round) = (String::new(), 1);
    // The last run, the limits it had, and how many rows were taken over after it.
    let (report, limits) = loop {
        let report = match discover(&flash, board.clone(), &overlay, &opts) {
            Ok(r) => r,
            Err(EmuError::InvalidImage(why)) => {
                eprint!("{}", refuse::does_not_fit(&a.flash, &flash, &why));
                return Ok(2);
            }
            Err(e) => return Err(usage(format!("{}: {e}", a.flash.display()))),
        };
        if a.rounds > 1 {
            let _ = writeln!(details, "== round {round}");
        }
        details.push_str(&emu_discover::text(&report));
        details.push_str(&compare(a, &report, &board.hooks)?);
        let mut limits = Limits { cfg: opts.cfg, poll_stop_max: a.poll_stop_max, added: 0 };
        let closed = matches!(summarize(&report, &limits).stop, Stop::Closed { .. });
        let (Some(how), Some(path), false) = (&a.apply, overlay_path, closed) else { break (report, limits) };
        let applied = apply_round(&mut overlay, &report, how, opts.cfg.poll_stop);
        limits.added = applied.len();
        overlay.save(path).map_err(|e| usage(e.to_string()))?;
        details.push_str(&applied_line(&overlay, applied.len(), path));
        if rounds > 1 {
            eprintln!(
                "round {round} of at most {rounds}: {} instructions, {} row(s) added to {}",
                number(report.run.icount),
                applied.len(),
                path.display()
            );
        }
        let longer = if applied.is_empty() { next_poll_stop(&report, &opts.cfg, a.poll_stop_max) } else { None };
        if round == rounds || (applied.is_empty() && longer.is_none()) {
            break (report, limits);
        }
        if let Some(n) = longer {
            let _ = writeln!(details, "no row applied and the run stopped on a poll: retrying with --poll-stop {n}");
            opts.cfg.poll_stop = n;
        }
        round += 1;
    };
    finish(a, &report, &limits, &details, &overlay)?;
    Ok(0)
}

/// Prints the summary and what was asked for, and writes the files.
fn finish(a: &DiscoverArgs, report: &Report, limits: &Limits, details: &str, overlay: &Overlay) -> anyhow::Result<()> {
    let summary = summarize(report, limits);
    let raw: Vec<String> = std::env::args().collect();
    let command = next::command(&raw, a, &summary.step, limits);
    print!("{}", summary_text(report, &summary, command.as_deref()));
    println!();
    if a.verbose {
        print!("{details}");
    } else {
        if a.compare_table.is_some() {
            print!("{}", compare(a, report, &emu_machine::Hooks::default())?);
        }
        println!(
            "Details: --verbose shows the {} register reads without an answer, the proposals and the loops; --out FILE writes them as JSON.",
            report.run.reads.len()
        );
    }
    let write = |path: &PathBuf, text: String| {
        std::fs::write(path, text).map_err(|e| usage(format!("cannot write {}: {e}", path.display())))
    };
    if let Some(path) = &a.out {
        let mut doc = emu_discover::to_json(report);
        if let Some(fields) = doc.as_object_mut() {
            fields.insert("summary".to_owned(), summary_json(report, &summary, command.as_deref()));
        }
        write(path, serde_json::to_string_pretty(&doc)? + "\n")?;
        println!("wrote {}", path.display());
    }
    if let (Some(path), true) = (&a.export_registers, a.overlay.is_some()) {
        write(path, overlay.registers_text())?;
    }
    Ok(())
}

/// The comparisons with a real table and with the board file's hook addresses.
fn compare(a: &DiscoverArgs, report: &Report, hooks: &emu_machine::Hooks) -> anyhow::Result<String> {
    let mut out = String::new();
    if let Some(path) = &a.compare_table {
        let real = StrictTable::load_file(path).map_err(|e| usage(e.to_string()))?;
        let c = compare_rows(&report.proposals, &real);
        let _ = writeln!(
            out,
            "compare rows: real read rows {}, found {}, extra {}, missed {}, access differs {}; precision {:.3}, recall {:.3}",
            c.real_read_rows,
            c.found.len(),
            c.extra.len(),
            c.missed.len(),
            c.access_differs.len(),
            c.precision(),
            c.recall()
        );
        let hex = |v: &[u32]| v.iter().take(40).map(|x| format!("{x:#x}")).collect::<Vec<_>>().join(" ");
        let _ = writeln!(
            out,
            "  extra: {}\n  missed: {}\n  access differs: {}",
            hex(&c.extra),
            hex(&c.missed),
            hex(&c.access_differs)
        );
    }
    let known: Vec<(&'static str, u32)> = [
        ("main_loop", hooks.main_loop),
        ("standby", hooks.standby),
        ("pm_read", hooks.pm_read),
        ("pm_key_xdata", hooks.pm_key_xdata),
    ]
    .into_iter()
    .filter_map(|(h, v)| v.map(|v| (h, v)))
    .collect();
    for (h, addr, found) in compare_hooks(&report.candidates, &known) {
        let _ = writeln!(
            out,
            "profile hook {h} {addr:#x}: {}",
            if found { "among the candidates" } else { "not among the candidates" }
        );
    }
    Ok(out)
}
