//! `emu-window-winit FLASH [options]`: the live OSD window on the Dell boot (`emu osd window` without `--headless`).
//! Loads like `emu osd window --cache`: a cached boot to the main loop (or a real boot), the draw hooks, the start-up
//! plug and settle, then the window. Offline and static: the machine and its fake peers only, nothing touches a monitor.

use emu_window::command::{Command, Zoom};
use emu_window::library;
use emu_window::models;
use emu_window::session::{LoadOpts, load};
use emu_window_winit::{Loader, Options, run_with};

const USAGE: &str = "usage: emu-window-winit FLASH_IMAGE [--board ID] [--no-cache] [--no-osd-quirk] [--ticks-per-frame N] [--idle-ticks N] [--settle N]
       [--no-hint] [--down N] [--opacity 0..63] [--crop X,Y,W,H] [--lang N] [--fps N] [--frames N] [--no-recorder] [--auto-state TICKS]
       [--library DIR] [--source FILE] [--drawn-menu] [--zoom N|fit] [--debug-keys] [--check]
keys: Enter/Space/Right OK, Up/W UP, Down/S DOWN, Esc/Backspace/Left BACK, P POWER, 1 BUTTON1, F1 PLUG, F2 UNPLUG; H help, T pause, M menu, F12 screenshot, F5 save state, F9 load, F6/F7 slot, R rewind, F8 flight recorder report; mouse: click the panel
menu: the system menu bar on macOS (File, Emulation, State, View, Debug, Help); --drawn-menu draws the bar in the window instead (the default elsewhere); M opens it from the keyboard
--library DIR (repeatable, searched 2 levels deep) adds a folder to the File menu's firmware list; the default folders are the top level of the repository and firmware-library
--source FILE replays an emu.source/1 timeline from the start; the Source menu plugs, unplugs, blanks and hotplugs the ports and opens files (also from .mstarfw/sources/)
--zoom N (1 to 8 points per frame pixel) or fit; keys + - 0 and Z (smooth) change it later, the View menu too
--debug-keys prints one stderr line per key, focus and click event (with the time and the redraw number): what the window received, what it made of it; and per press how many ticks the firmware saw it down; a press is down 300 ticks at any speed
--no-hint hides the \"OK again for menu\" note the status line shows while the Dell shortcut bar is up
--check parses the arguments, loads the image, builds the loop, prints what it would do and exits 0 without opening a window
--board ID forces a board profile (default: picked by the image's identity checks)
--no-osd-quirk skips the start-up key presses some boards need for a readable menu (Dough)
--frames N closes the window by itself after N redraws (smoke test)
--no-recorder switches the flight recorder (ring of the last 4096 blocks) off; --auto-state TICKS sets the rolling checkpoint spacing (default 5000, 0 off)
a halt writes a report and a state under .mstarfw/window/ (git-ignored; never commit)
opt-in models (all but --trust make the load a real boot): --settings FILE, --gfx-view (key E), --timer-model, --watchdog,
--irq-controller, --interrupt-delivery nested|vector, --dcache, --dcache-ge, --trust LO:HI; key I shows what they found
File > Settings Profile lists emulator-rs/data/settings and --profiles DIR";

#[derive(Debug)]
struct Args {
    flash: String,
    board: Option<String>,
    library: Vec<std::path::PathBuf>,
    load: LoadOpts,
    opts: Options,
    zoom: Option<Zoom>,
    source: Option<std::path::PathBuf>,
    check: bool,
    profiles: Vec<std::path::PathBuf>,
}

fn num<T: std::str::FromStr>(flag: &str, v: Option<&String>) -> Result<T, String> {
    v.and_then(|s| s.parse().ok()).ok_or_else(|| format!("{flag} needs a number\n{USAGE}"))
}

fn parse(mut it: impl Iterator<Item = String>) -> Result<Args, String> {
    let mut a = Args {
        flash: String::new(),
        board: None,
        library: Vec::new(),
        zoom: None,
        source: None,
        check: false,
        profiles: Vec::new(),
        load: LoadOpts::default(),
        opts: Options { exit_after_frames: None, max_fps: 60, native_menu: true, debug_keys: false },
    };
    while let Some(arg) = it.next() {
        match arg.as_str() {
            "--board" => a.board = Some(it.next().ok_or(USAGE)?),
            "--library" => a.library.push(it.next().ok_or(USAGE)?.into()),
            "--source" => a.source = Some(it.next().ok_or(USAGE)?.into()),
            "--profiles" => a.profiles.push(it.next().ok_or(USAGE)?.into()),
            "--drawn-menu" => a.opts.native_menu = false,
            "--check" => a.check = true,
            "--debug-keys" => a.opts.debug_keys = true,
            "--zoom" => {
                let v = it.next().ok_or(USAGE)?;
                a.zoom = Some(if v == "fit" { Zoom::Fit } else { Zoom::Times(num("--zoom", Some(&v))?) });
            }
            "--no-cache" => a.load.cache = false,
            "--no-osd-quirk" => a.load.quirk = false,
            "--no-recorder" => a.load.recorder = false,
            "--no-hint" => a.load.hint = false,
            "--auto-state" => a.load.auto = num(&arg, it.next().as_ref())?,
            "--ticks-per-frame" => a.load.ticks = num(&arg, it.next().as_ref())?,
            "--idle-ticks" => a.load.idle = num(&arg, it.next().as_ref())?,
            "--settle" => a.load.settle = num(&arg, it.next().as_ref())?,
            "--down" => a.load.down = num(&arg, it.next().as_ref())?,
            "--opacity" => a.load.opacity = num(&arg, it.next().as_ref())?,
            "--lang" => a.load.lang = num(&arg, it.next().as_ref())?,
            "--fps" => a.opts.max_fps = num(&arg, it.next().as_ref())?,
            "--frames" => a.opts.exit_after_frames = Some(num(&arg, it.next().as_ref())?),
            "--crop" => {
                let v: Vec<usize> = it.next().ok_or(USAGE)?.split(',').filter_map(|s| s.parse().ok()).collect();
                a.load.crop = Some(<[usize; 4]>::try_from(v).map_err(|_| format!("--crop needs X,Y,W,H\n{USAGE}"))?);
            }
            "-h" | "--help" => return Err(USAGE.to_owned()),
            s if a.load.models.arg(s, &mut || it.next()).map_err(|e| format!("{e}\n{USAGE}"))? => {}
            s if s.starts_with("--") => return Err(format!("unknown option {s}\n{USAGE}")),
            _ if a.flash.is_empty() => a.flash = arg,
            _ => return Err(format!("unexpected {arg}\n{USAGE}")),
        }
    }
    if a.flash.is_empty() { Err(USAGE.to_owned()) } else { Ok(a) }
}

fn go(a: &Args) -> Result<(), String> {
    let path = std::path::PathBuf::from(&a.flash);
    let mut o = a.load.clone();
    o.board.clone_from(&a.board);
    let t0 = std::time::Instant::now();
    eprintln!(
        "loading {} (the first load of an image boots the firmware: up to a few minutes; later ones use the snapshot cache)",
        a.flash
    );
    let mut app = load(&path, &o)?;
    eprintln!("loaded in {:.1} s; opening the window", t0.elapsed().as_secs_f64());
    // a switch from the menu detects the board from the image itself
    o.board = None;
    let mut roots = std::env::current_dir().map(|d| library::default_roots(&d)).unwrap_or_default();
    roots.extend(a.library.iter().map(|d| library::Root { dir: d.clone(), depth: library::MAX_DEPTH }));
    app.set_library_roots(roots);
    let mut profiles = std::env::current_dir().map(|d| models::default_profiles(&d)).unwrap_or_default();
    profiles.extend(a.profiles.iter().flat_map(|d| models::profiles_in(d)));
    app.set_profiles(profiles);
    app.set_current_profile(o.models.settings.clone());
    if let Some(f) = &a.source {
        app.add_source_file(f.clone());
        app.open_source(f)?;
    }
    if let Some(z) = a.zoom {
        app.run(Command::Zoom(z))?;
    }
    for l in app.controls.describe() {
        println!("button {l}");
    }
    if a.check {
        println!(
            "check: ok: image {} loaded, {} ticks per redraw ({} idle), debug-keys {}, native menu {}, max fps {}; would open the window",
            a.flash, o.ticks, o.idle, a.opts.debug_keys, a.opts.native_menu, a.opts.max_fps
        );
        return Ok(());
    }
    let loader: Loader<_, _> = Box::new(move |p, profile| {
        let mut o = o.clone();
        o.models.settings = profile.map(std::path::Path::to_path_buf);
        load(p, &o)
    });
    run_with(app, a.opts, Some(loader))
}

fn main() -> std::process::ExitCode {
    match parse(std::env::args().skip(1)).and_then(|a| go(&a)) {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{e}");
            std::process::ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::panic)]
    use super::*;

    fn args(s: &str) -> Result<Args, String> {
        parse(s.split_whitespace().map(str::to_owned))
    }

    #[test]
    fn debug_keys_is_accepted_before_or_after_the_image_and_with_other_flags() {
        for s in [
            "img.bin --debug-keys",
            "--debug-keys img.bin",
            "img.bin --zoom 2 --debug-keys --fps 30",
            "--idle-ticks 10 --debug-keys img.bin --drawn-menu --check",
        ] {
            let a = args(s).unwrap_or_else(|e| panic!("{s}: {e}"));
            assert!(a.opts.debug_keys, "{s}");
            assert_eq!(a.flash, "img.bin", "{s}");
        }
    }

    #[test]
    fn check_and_the_defaults() {
        let a = args("img.bin --check").unwrap();
        assert!(a.check && !a.opts.debug_keys && a.opts.native_menu);
        assert!(!args("img.bin").unwrap().check);
    }

    #[test]
    fn model_flags_are_read_and_off_by_default() {
        assert_eq!(args("img.bin").unwrap().load.models, models::Models::default());
        let m = args("--watchdog img.bin --gfx-view --settings p.json --trust 0x10:0x20").unwrap().load.models;
        assert!(m.watchdog && m.gfx && m.needs_power_on());
        assert_eq!(m.settings.as_deref(), Some(std::path::Path::new("p.json")));
        assert_eq!(m.trust, ["0x10:0x20"]);
        assert!(args("img.bin --interrupt-delivery sideways").is_err());
    }

    #[test]
    fn errors_name_the_problem() {
        assert!(args("--debug-keys").is_err(), "no image");
        assert!(args("img.bin --nope").unwrap_err().contains("unknown option --nope"));
        assert!(args("a.bin b.bin").unwrap_err().contains("unexpected b.bin"));
    }
}
