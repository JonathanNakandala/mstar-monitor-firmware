//! The command line of the next step, made from the one that was typed, so that it can be pasted as it is.

use super::DiscoverArgs;
use emu_discover::{Config, Limits, Step};
use std::path::Path;

/// Rounds the next command asks for.
const ROUNDS: &str = "8";
/// The options the next step sets itself.
const SET_HERE: [&str; 5] = ["--steps", "--poll-stop", "--overlay", "--apply", "--rounds"];

/// The command for `step`, or `None` if no command helps. `raw` is the command line as typed, the program included.
pub fn command(raw: &[String], a: &DiscoverArgs, step: &Step, limits: &Limits) -> Option<String> {
    let (cfg, apply, rounds) = match step {
        Step::Again { steps, poll_stop, .. } => (Config { steps: *steps, poll_stop: *poll_stop }, "safe", true),
        Step::Take { id, .. } => (limits.cfg, id.as_str(), false),
        Step::Run => return Some(join(&normal_run(raw, a))),
        Step::Person(_) | Step::Nothing => return None,
    };
    let mut out = without(raw, &SET_HERE);
    let mut set = |name: &str, value: String| out.extend([name.to_owned(), value]);
    let default = Config::default();
    if cfg.steps != default.steps {
        set("--steps", cfg.steps.to_string());
    }
    if cfg.poll_stop != default.poll_stop {
        set("--poll-stop", cfg.poll_stop.to_string());
    }
    set("--overlay", a.overlay.as_ref().map_or_else(|| new_overlay(&a.board), |p| p.display().to_string()));
    set("--apply", apply.to_owned());
    if rounds {
        set("--rounds", ROUNDS.to_owned());
    }
    Some(join(&out))
}

/// `emu [global flags] run FILE --board BOARD --ticks 2000`.
fn normal_run(raw: &[String], a: &DiscoverArgs) -> Vec<String> {
    let mut out: Vec<String> = raw.iter().take_while(|w| *w != "discover").cloned().collect();
    out.extend(["run".to_owned(), a.flash.display().to_string()]);
    if a.board != "auto" {
        out.extend(["--board".to_owned(), a.board.clone()]);
    }
    out.extend(["--ticks".to_owned(), "2000".to_owned()]);
    out
}

/// The words without the named options and their values (`--steps 5` and `--steps=5`).
fn without(raw: &[String], names: &[&str]) -> Vec<String> {
    let mut out = Vec::new();
    let mut words = raw.iter();
    while let Some(w) = words.next() {
        if names.contains(&w.as_str()) {
            words.next();
        } else if !names.iter().any(|n| w.strip_prefix(n).is_some_and(|rest| rest.starts_with('='))) {
            out.push(w.clone());
        }
    }
    out
}

/// A file name for a new overlay: beside a board file, else in the current folder. Never an existing file, whose rows would
/// be mixed in.
fn new_overlay(board: &str) -> String {
    let dir = Path::new(board).parent().filter(|_| Path::new(board).is_file()).unwrap_or(Path::new(""));
    free(dir, "overlay", ".json")
}

/// The first of `NAME`, `NAME-2`, ... that does not exist in `dir`.
pub fn free(dir: &Path, stem: &str, ending: &str) -> String {
    let mut path = dir.join(format!("{stem}{ending}"));
    let mut n = 2;
    while path.exists() {
        path = dir.join(format!("{stem}-{n}{ending}"));
        n += 1;
    }
    path.display().to_string()
}

/// The words as one shell command line.
pub fn join(words: &[String]) -> String {
    words.iter().map(|w| quote(w)).collect::<Vec<_>>().join(" ")
}

/// A word for a POSIX shell.
fn quote(w: &str) -> String {
    let plain = |c: char| c.is_ascii_alphanumeric() || "_-./=:,+@%".contains(c);
    if !w.is_empty() && w.chars().all(plain) { w.to_owned() } else { format!("'{}'", w.replace('\'', "'\\''")) }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn words(s: &str) -> Vec<String> {
        s.split_whitespace().map(str::to_owned).collect()
    }

    #[test]
    fn options_are_replaced_in_both_spellings() {
        let raw = words("emu discover a.bin --steps 5 --no-table --rounds=3 --poll-stop-max 9 --apply all");
        assert_eq!(join(&without(&raw, &SET_HERE)), "emu discover a.bin --no-table --poll-stop-max 9");
    }

    #[test]
    fn a_name_with_spaces_and_quotes_survives_the_shell() {
        assert_eq!(quote("a(1) b.bin"), "'a(1) b.bin'");
        assert_eq!(quote("it's"), "'it'\\''s'");
        assert_eq!(quote("my-u2718q/x.json"), "my-u2718q/x.json");
    }
}
