//! `emu run`: execute a firmware image to a stop condition and report. An ELF file goes to [`super::program`].

use super::program::{self, ProgramArgs};
use crate::cli::{Image, Target};
use crate::exec::{has_target, run_target};
use crate::{errors::usage, format, load, record};
use clap::Args;
use emu_machine::RunEnd;

/// `emu run`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only the files and folders given with `--stack-json`, `--dcache-json`, `--trust-json`, `--gfx-render` and `--cell-render`, and with `--cache`, starts saved in `.emu-cache/`."
)]
pub struct RunArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Stop condition.
    #[command(flatten)]
    pub target: Target,
    /// Print the full state as JSON instead of the summary.
    #[arg(long)]
    pub json: bool,
    /// Options for an ELF program.
    #[command(flatten)]
    pub program: ProgramArgs,
    #[command(flatten)]
    pub cache: crate::cached::CacheFlag,
    #[command(flatten)]
    pub stack: crate::stack_flags::StackArgs,
    #[command(flatten)]
    pub dcache: crate::dcache_flags::DcacheArgs,
    #[command(flatten)]
    pub trust: crate::trust_flags::TrustArgs,
    #[command(flatten)]
    pub gfx: crate::gfx_flag::GfxArgs,
}

impl RunArgs {
    /// The first option given that only a firmware image has.
    fn firmware_option(&self) -> Option<&'static str> {
        let (i, t) = (&self.image, &self.target);
        [
            (t.steps.is_some(), "--steps"),
            (t.until_pc.is_some(), "--until-pc"),
            (t.ticks.is_some(), "--ticks"),
            (i.registers.is_some(), "--registers"),
            (i.patch.is_some(), "--patch"),
            (i.eeprom.is_some(), "--eeprom"),
            (i.eeprom_blank, "--eeprom-blank"),
            (i.settings.is_some(), "--settings"),
            (self.json, "--json"),
            (self.cache.cache, "--cache"),
            (self.stack.stack, "--stack"),
            (self.dcache.dcache, "--dcache"),
            (!self.trust.trust.is_empty(), "--trust"),
            (self.gfx.wanted(), "--gfx-render"),
        ]
        .into_iter()
        .find_map(|(given, name)| given.then_some(name))
    }
}

/// Refuses options that a firmware image does not take, or not together.
fn check_options(a: &RunArgs) -> anyhow::Result<()> {
    if a.program.stats {
        return Err(usage("--stats is for ELF programs"));
    }
    if !has_target(&a.target) {
        return Err(usage("emu run needs one of --steps N, --until-pc ADDR, --ticks N"));
    }
    if a.cache.cache && !a.trust.trust.is_empty() {
        return Err(usage("--trust observes the whole run: it cannot be used with --cache"));
    }
    if a.cache.cache && a.gfx.wanted() {
        return Err(usage("--gfx-render and --cell-render watch the run from power-on: not with --cache"));
    }
    Ok(())
}

/// Runs the command.
pub fn run(a: &RunArgs) -> anyhow::Result<u8> {
    if program::is_program(&a.image.flash) {
        return Ok(program::run(&a.image.flash, &a.image.board, a.target.limit, &a.program, a.firmware_option()));
    }
    check_options(a)?;
    let cached = if a.cache.cache { crate::cached::run(&a.image, &a.target)? } else { None };
    let mut gfx = None;
    let (m, outcome) = if let Some(done) = cached {
        done
    } else {
        let mut m = load::machine(&a.image)?;
        gfx = a.gfx.attach(&mut m)?;
        a.dcache.attach(&mut m, gfx.as_ref().is_some_and(crate::gfx_flag::Gfx::engine))?;
        a.stack.attach(&mut m)?;
        a.trust.attach(&mut m)?;
        let outcome = match run_target(&mut m, &a.target) {
            Ok(o) => o,
            Err(e) => {
                if let Some(g) = &mut gfx {
                    g.finish(&mut m)?;
                }
                a.stack.finish(&mut m)?;
                a.trust.finish(&mut m)?;
                a.dcache.finish(&mut m)?;
                return Err(e);
            }
        };
        (m, outcome)
    };
    let mut m = m;
    if let Some(g) = &mut gfx {
        g.finish(&mut m)?;
    }
    if a.json {
        println!("{}", record::of_machine(&m, "run", true));
        a.trust.finish(&mut m)?;
        let dcache = a.dcache.finish(&mut m)?;
        return Ok(a.stack.finish(&mut m)?.max(dcache));
    }
    println!("{}", format::summary(&m));
    if let Some((end, passes)) = outcome.session {
        let why = match end {
            RunEnd::Time => "time",
            RunEnd::Standby => "standby",
        };
        println!("session ended: {why}, {passes} main-loop passes");
        for line in crate::events_file::fired_lines(&outcome.fired) {
            println!("{line}");
        }
    }
    a.trust.finish(&mut m)?;
    let dcache = a.dcache.finish(&mut m)?;
    Ok(a.stack.finish(&mut m)?.max(dcache))
}
