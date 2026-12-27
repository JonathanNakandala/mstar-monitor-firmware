//! `emu keys`: a key-script session (stage 1). Commands come from a file or stdin; each key becomes a board event
//! on the machine's event path; time advances in virtual-tick slices and each slice prints one state line.

use crate::cli::Image;
use crate::errors::usage;
use crate::exec::stop;
use crate::osd::{Capture, OsdOpts};
use clap::{Args, ValueEnum};
use emu_keys::{Cmd, Driver, Observed, Probe, parse, parse_line};
use emu_machine::cache::{BootTarget, Cache};
use emu_machine::{BOOT_LIMIT, Machine};
use std::cell::RefCell;
use std::io::BufRead;
use std::path::PathBuf;
use std::time::{Duration, Instant};

/// Which lines to print.
#[derive(ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lines {
    /// The state at every `--slice`, and what `commands` prints.
    Slices,
    /// Button presses, markers and the states asked for.
    Commands,
    /// Only the state at the end.
    None,
}

/// `emu keys`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only the log and the folder given with `--osd-log` and `--osd-render`, and with `--cache`, starts saved in `.emu-cache/`."
)]
pub struct KeysArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// File with the commands, such as `plug`, `wait 9000` and `tap ok`. With `-` or without this option they are
    /// read from standard input. All commands: `emulator-rs/docs/osd.md`.
    #[arg(long, value_name = "FILE|-")]
    pub script: Option<PathBuf>,
    /// Print the state every this many ticks.
    #[arg(long, default_value_t = 250)]
    pub slice: u32,
    /// Keep the started machine in `.emu-cache/` and continue from there next time.
    #[arg(long)]
    pub cache: bool,
    /// What to print.
    #[arg(long, value_enum, default_value = "slices")]
    pub lines: Lines,
    /// Run no faster than this many ticks a second. 0: as fast as possible. The result is the same.
    #[arg(long, default_value_t = 0)]
    pub pace: u32,
    /// OSD capture and render.
    #[command(flatten)]
    pub osd: OsdOpts,
}

fn boot(a: &KeysArgs, flash: &[u8], board: &emu_machine::Board) -> anyhow::Result<Machine> {
    let cacheable = a.cache
        && a.image.registers.is_none()
        && a.image.eeprom.is_none()
        && !a.image.eeprom_blank
        && a.image.settings.is_none()
        && !crate::timer_flag::on();
    if cacheable {
        match Cache::from_env().boot(flash, board, &BootTarget::MAIN_LOOP) {
            Ok(b) => {
                eprintln!("snapshot cache: {:?}", b.source);
                crate::pm_flags::report(&b.machine);
                return Ok(b.machine);
            }
            Err(e) => eprintln!("snapshot cache: {e}; booting for real"),
        }
    }
    let mut m = crate::load::machine(&a.image)?;
    m.main_loop().and_then(|at| m.run_until(&[at], BOOT_LIMIT)).map_err(|e| stop(&m, e))?;
    Ok(m)
}

/// The state bytes the record reads: those of the board's OSD map, if it has one.
pub(crate) fn probe(map: Option<&emu_osd::OsdMap>) -> Probe {
    map.map_or_else(Probe::default, |m| Probe {
        ui_state: m.ui_state,
        page_var: m.page_var,
        focus_word: m.focus_word,
        names: Vec::new(),
    })
    .with_names(&emu_keys::DELL_UI_NAMES)
}

/// What the observer of the driver prints, and the markers it collects for the log.
struct Printer {
    lines: Lines,
    pace: u32,
    wall: Instant,
    tick0: u32,
    marks: RefCell<Vec<(String, emu_keys::Record)>>,
}

impl Printer {
    fn observe(&self, o: &Observed) {
        match *o {
            Observed::Slice(r) => {
                if self.lines == Lines::Slices {
                    println!("slice {}", r.line());
                }
                if self.pace > 0 {
                    let due = f64::from(r.tick.saturating_sub(self.tick0)) / f64::from(self.pace);
                    std::thread::sleep(Duration::from_secs_f64(due).saturating_sub(self.wall.elapsed()));
                }
            }
            Observed::Posted(n) if self.lines != Lines::None => println!("post {n}"),
            Observed::Mark(l, r) => {
                if self.lines != Lines::None {
                    println!("mark {l}: {}", r.line());
                }
                self.marks.borrow_mut().push((l.to_owned(), r.clone()));
            }
            Observed::State(r) => println!("state {}", r.line()),
            Observed::Posted(_) => {}
        }
    }
}

type Commands = Box<dyn Iterator<Item = anyhow::Result<Cmd>>>;

/// The commands: a parsed file, or stdin read line by line as the session goes.
fn commands(path: Option<&PathBuf>) -> anyhow::Result<Commands> {
    let Some(p) = path.filter(|p| p.as_os_str() != "-") else {
        return Ok(Box::new(std::io::stdin().lock().lines().enumerate().filter_map(|(i, line)| {
            let cmd = line
                .map_err(anyhow::Error::from)
                .and_then(|l| parse_line(&l).map_err(|e| usage(format!("stdin line {}: {e}", i + 1))));
            cmd.transpose()
        })));
    };
    let text = String::from_utf8(crate::load::read_file(p)?).map_err(|e| usage(format!("{}: {e}", p.display())))?;
    let cmds = parse(&text).map_err(|e| usage(format!("{}: {e}", p.display())))?;
    Ok(Box::new(cmds.into_iter().map(Ok)))
}

/// Runs `emu keys`.
pub fn run(a: &KeysArgs) -> anyhow::Result<u8> {
    let mut cmds = commands(a.script.as_ref())?;
    let (flash, board) = crate::load::flash_and_board(&a.image)?;
    let mut mach = boot(a, &flash, &board)?;
    let mut capture = a.osd.wanted().then(|| Capture::start(&mut mach, &a.osd)).transpose()?;
    let state = probe(crate::osd::map_for(&a.osd, mach.board()).ok().as_ref());
    let mut driver = Driver::start(&mut mach, state, a.slice).map_err(|e| stop(&mach, e))?;
    let tick0 = driver.record(&mut mach).map_err(|e| stop(&mach, e))?.tick;
    let out = Printer { lines: a.lines, pace: a.pace, wall: Instant::now(), tick0, marks: RefCell::default() };
    while let Some(cmd) = cmds.next().transpose()? {
        let go = driver.exec(&mut mach, &cmd, &mut |o| out.observe(&o)).map_err(|e| stop(&mach, e))?;
        let marks: Vec<_> = out.marks.borrow_mut().drain(..).collect();
        if let Some(c) = &capture {
            for (label, rec) in marks {
                c.mark(&mut mach, &label, &rec);
            }
        }
        if !go {
            break;
        }
    }
    let end = driver.record(&mut mach).map_err(|e| stop(&mach, e))?;
    driver.close(&mut mach);
    println!("done {}", end.line());
    if let Some(c) = capture.take() {
        c.finish(&mut mach, &flash, &a.osd)?;
    }
    Ok(0)
}
