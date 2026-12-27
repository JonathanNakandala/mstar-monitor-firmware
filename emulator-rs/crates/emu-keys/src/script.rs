//! The key-script language: one command per line, `#` starts a comment.
//!
//! * `plug`, `unplug`: the board's `source_plug_dp1` / `source_unplug_dp1` event.
//! * `wait N`: run N virtual ticks.
//! * `press KEY`, `release`: post `key_press_KEY` / `key_release_all` (no time passes).
//! * `tap KEY [HOLD [GAP]]`: press, run HOLD ticks (default 300), release, run GAP ticks (default 3000).
//! * `event NAME`: post any event of the board (`emu board events ID`).
//! * `mark LABEL`: a marker in the log. `state`: print the state record now. `quit`.
//!
//! Key names are the board's own `key_press_*` event names (`menu`, `exit`, `button1`, `power`, `raw_10`, ...); `ok`, `up`,
//! `down` and `back` are aliases of `menu`, `button2`, `button3` and `exit` where the board has those (the Dell roles).

/// Default ticks a key is held by `tap`.
pub const HOLD: u32 = 300;
/// Default ticks `tap` waits after the release (the debounce wants the same value twice, 0x19 timer counts apart).
pub const GAP: u32 = 3000;

/// One command.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Cmd {
    /// Post a named event (`plug`, `unplug`, `release`, `event` become this).
    Event(String),
    /// Post `key_press_KEY` (aliases resolve at run time).
    Press(String),
    /// Run this many ticks.
    Wait(u32),
    /// Press, hold, release, wait.
    Tap {
        /// Key name as written (aliases resolve against the board at run time).
        key: String,
        /// Ticks held.
        hold: u32,
        /// Ticks after the release.
        gap: u32,
    },
    /// A marker.
    Mark(String),
    /// Print the state record now.
    State,
    /// End the session.
    Quit,
}

/// The event a key name stands for on a board with `events`: `key_press_<name>`, after the aliases.
///
/// # Errors
/// A text listing the board's key events when none matches.
pub fn key_event(name: &str, events: &[String]) -> Result<String, String> {
    if let Some(code) = ladder_role(name, events) {
        return Ok(format!("key_press_{code}"));
    }
    let alias = match name {
        "ok" => "menu",
        "up" => "button2",
        "down" => "button3",
        "back" => "exit",
        other => other,
    };
    let want = format!("key_press_{alias}");
    if events.contains(&want) {
        return Ok(want);
    }
    let keys: Vec<&str> = events.iter().filter_map(|e| e.strip_prefix("key_press_")).collect();
    Err(format!("no key {name:?} on this board (keys: {})", keys.join(", ")))
}

/// The roles of the Dough Spectrum One's six ladder codes, as seen in its menus [C run for what each does;
/// which physical button or direction it is is not established]. The sixth code, `code_fe`, gets no role: it looks like
/// power [I], and the run stops at an unknown register some way into what it does.
const DOUGH_ROLES: [(&str, &str); 5] =
    [("menu", "code_fd"), ("ok", "code_df"), ("back", "code_ef"), ("up", "code_fb"), ("down", "code_f7")];
const DOUGH_CODES: [&str; 6] = ["code_fd", "code_df", "code_ef", "code_fb", "code_f7", "code_fe"];

/// The code of role `name` on a board whose keys are exactly those six codes.
fn ladder_role(name: &str, events: &[String]) -> Option<&'static str> {
    let has = |code: &str| events.iter().any(|e| e.strip_prefix("key_press_") == Some(code));
    let code = DOUGH_ROLES.iter().find(|(role, _)| *role == name)?.1;
    DOUGH_CODES.iter().all(|c| has(c)).then_some(code)
}

fn ticks(word: Option<&str>, what: &str, default: Option<u32>) -> Result<u32, String> {
    match word {
        None => default.ok_or_else(|| format!("{what}: a number of ticks is needed")),
        Some(w) => w.replace('_', "").parse().map_err(|_| format!("{what}: {w:?} is not a number of ticks")),
    }
}

/// Parses one line; `None` for a blank or comment line.
///
/// # Errors
/// A text naming the command and what is wrong.
pub fn parse_line(line: &str) -> Result<Option<Cmd>, String> {
    let line = line.split('#').next().unwrap_or("").trim();
    let mut w = line.split_whitespace();
    let Some(verb) = w.next() else { return Ok(None) };
    let cmd = match verb {
        "plug" => Cmd::Event("source_plug_dp1".into()),
        "unplug" => Cmd::Event("source_unplug_dp1".into()),
        "release" => Cmd::Event("key_release_all".into()),
        "wait" => Cmd::Wait(ticks(w.next(), "wait", None)?),
        "press" => Cmd::Press(w.next().ok_or("press: a key name is needed")?.to_owned()),
        "tap" => {
            let key = w.next().ok_or("tap: a key name is needed")?.to_owned();
            let hold = ticks(w.next(), "tap hold", Some(HOLD))?;
            Cmd::Tap { key, hold, gap: ticks(w.next(), "tap gap", Some(GAP))? }
        }
        "event" => Cmd::Event(w.next().ok_or("event: an event name is needed")?.to_owned()),
        "mark" => Cmd::Mark(w.collect::<Vec<_>>().join(" ")),
        "state" => Cmd::State,
        "quit" | "exit" => Cmd::Quit,
        other => {
            return Err(format!(
                "unknown command {other:?} (plug, unplug, wait, press, release, tap, event, mark, state, quit)"
            ));
        }
    };
    Ok(Some(cmd))
}

/// Parses a whole script; the error names the line.
///
/// # Errors
/// The first bad line, as `line N: ...`.
pub fn parse(text: &str) -> Result<Vec<Cmd>, String> {
    let mut out = Vec::new();
    for (i, l) in text.lines().enumerate() {
        if let Some(c) = parse_line(l).map_err(|e| format!("line {}: {e}", i + 1))? {
            out.push(c);
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_script_parses_with_defaults_and_comments() {
        let c = parse("plug\nwait 10_000 # settle\n\ntap ok\ntap down 100 200\nmark a b\n").unwrap();
        assert_eq!(c[0], Cmd::Event("source_plug_dp1".into()));
        assert_eq!(c[1], Cmd::Wait(10_000));
        assert_eq!(c[2], Cmd::Tap { key: "ok".into(), hold: HOLD, gap: GAP });
        assert_eq!(c[3], Cmd::Tap { key: "down".into(), hold: 100, gap: 200 });
        assert_eq!(c[4], Cmd::Mark("a b".into()));
    }

    #[test]
    fn errors_name_the_line() {
        assert!(parse("plug\nwait x\n").unwrap_err().starts_with("line 2: wait"));
        assert!(parse("jump\n").unwrap_err().contains("unknown command"));
    }

    #[test]
    fn keys_resolve_through_aliases() {
        let ev: Vec<String> = ["key_press_menu", "key_press_button2", "key_press_exit"].map(String::from).to_vec();
        assert_eq!(key_event("ok", &ev).unwrap(), "key_press_menu");
        assert_eq!(key_event("up", &ev).unwrap(), "key_press_button2");
        assert!(key_event("down", &ev).unwrap_err().contains("keys: menu, button2, exit"));
    }

    #[test]
    fn the_dough_codes_have_roles_only_when_all_six_are_there() {
        let ev: Vec<String> =
            ["df", "ef", "f7", "fb", "fd", "fe"].iter().map(|c| format!("key_press_code_{c}")).collect();
        assert_eq!(key_event("ok", &ev).unwrap(), "key_press_code_df");
        assert_eq!(key_event("menu", &ev).unwrap(), "key_press_code_fd");
        assert_eq!(key_event("code_fb", &ev).unwrap(), "key_press_code_fb");
        assert!(key_event("ok", &ev[..5]).is_err());
    }
}
