//! The command line of `osd-discover`: `osd-discover IMAGE [--board ID] [--out DIR] [--calibrate] [--no-walk] [--no-validate] [--learn]`: runs the staged discovery on an image
//! and writes `candidate_map.json`, `report.txt` and `samples.json` under `.mstarfw/` (never into `emu-osd/data`).

use crate::pipeline::{Options, discover};
use crate::{report, validate::validate};
use emu_osd::OsdMap;
use std::path::{Path, PathBuf};

fn ignored(p: &Path) -> bool {
    let abs = std::path::absolute(p).unwrap_or_else(|_| p.to_path_buf());
    abs.components().any(|c| c.as_os_str() == ".mstarfw") || abs.starts_with(std::env::temp_dir())
}

/// Runs the tool on command-line style arguments (see the module text). Prints the report and writes the files.
///
/// # Errors
/// A one-line text: a bad option, an unreadable image, a boot failure, or an output folder outside `.mstarfw/`.
pub fn run(args: &[String]) -> Result<(), String> {
    let mut o = Options::default();
    let (mut image, mut out, mut calibrate, mut validate_it) = (None, None, false, true);
    let mut family = String::from("auto");
    let mut it = args.iter();
    while let Some(a) = it.next() {
        let mut val = |what: &str| it.next().cloned().ok_or_else(|| format!("{what} needs a value"));
        match a.as_str() {
            "--board" => o.board = Some(val("--board")?),
            "--out" => out = Some(PathBuf::from(val("--out")?)),
            "--calibrate" => calibrate = true,
            "--no-walk" => o.walk = false,
            "--learn" => o.learn = true,
            "--no-validate" => validate_it = false,
            "--family" => family = val("--family")?,
            "--draw-top" => o.draw_top = val("--draw-top")?.parse().map_err(|_| "--draw-top: a number")?,
            f if f.starts_with("--") => return Err(format!("unknown option {f}")),
            f => image = Some(PathBuf::from(f)),
        }
    }
    let image = image.ok_or(
        "usage: osd-discover IMAGE [--board ID] [--out DIR] [--calibrate] [--no-walk] [--no-validate] [--draw-top N] [--family auto|a|b]",
    )?;
    let flash = emu_core::dump::read(&image).map_err(|e| format!("{}: {e}", image.display()))?;
    let b = match family.as_str() {
        "a" => false,
        "b" => true,
        "auto" => crate::gopwalk::detect_family(&flash, o.board.as_deref(), o.learn)? == crate::gop::Family::GopWindows,
        f => return Err(format!("--family {f}: auto, a or b")),
    };
    if b {
        return run_gop(&flash, &o, out);
    }
    let mut found = discover(&flash, &o)?;
    if !o.learn && found.walk_error.as_deref().is_some_and(|e| e.contains("unknown register")) {
        eprintln!("osd-discover: the walk stopped on an unknown register; running again in learn mode");
        o.learn = true;
        found = discover(&flash, &o)?;
    }
    let dir = out.unwrap_or_else(|| PathBuf::from(".mstarfw/discover").join(&found.board));
    if !ignored(&dir) {
        return Err(format!("{}: outputs hold proposals about vendor code; write them under .mstarfw/", dir.display()));
    }
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let validation = match (&found.plan, &found.parts, validate_it && found.candidate.complete()) {
        (Some(plan), Ok(parts), true) => {
            Some(validate(&flash, &found.board, found.learn, &found.candidate, plan, parts, Some(&dir.join("render"))))
        }
        _ => None,
    };
    let rows = calibrate.then(|| OsdMap::for_board(&found.board).map(|t| report::calibrate(&found, &t))).flatten();
    let text = report::text(&found, validation.as_ref(), rows.as_deref());
    std::fs::write(dir.join("samples.json"), report::samples_json(&found).to_string()).map_err(|e| e.to_string())?;
    std::fs::write(dir.join("report.txt"), &text).map_err(|e| e.to_string())?;
    let map = serde_json::to_string_pretty(&found.candidate.to_json()).map_err(|e| e.to_string())?;
    std::fs::write(dir.join("candidate_map.json"), map + "\n").map_err(|e| e.to_string())?;
    print!("{text}");
    println!("wrote {}/report.txt and candidate_map.json", dir.display());
    Ok(())
}

/// The second family (hardware graphics windows): the run, the files under `.mstarfw/discover/BOARD` and the text.
fn run_gop(flash: &[u8], o: &Options, out: Option<PathBuf>) -> Result<(), String> {
    use crate::{gopout, gopwalk};
    let mut r = gopwalk::run(flash, o.board.as_deref(), o.learn, 6)?;
    if !o.learn && r.walk_error.as_deref().is_some_and(|e| e.contains("unknown register")) {
        eprintln!("osd-discover: the walk stopped on an unknown register; running again in learn mode");
        r = gopwalk::run(flash, o.board.as_deref(), true, 6)?;
    }
    let dir = out.unwrap_or_else(|| PathBuf::from(".mstarfw/discover").join(&r.board));
    if !ignored(&dir) {
        return Err(format!("{}: outputs hold proposals about vendor code; write them under .mstarfw/", dir.display()));
    }
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let w = |n: &str, t: String| std::fs::write(dir.join(n), t).map_err(|e| e.to_string());
    w("candidate_map.json", serde_json::to_string_pretty(&gopout::map_json(&r)).map_err(|e| e.to_string())? + "\n")?;
    w("rects.jsonl", gopout::rect_log(&r))?;
    w("boxes.txt", gopout::boxes(&r))?;
    let text = gopout::report(&r);
    w("report.txt", text.clone())?;
    print!("{text}");
    println!("wrote {}/report.txt, candidate_map.json, rects.jsonl and boxes.txt", dir.display());
    Ok(())
}
