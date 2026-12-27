//! A headless input script: what a user would do in the window, as lines, so the loop can run (and be tested) with no
//! display. One step per line, `#` comments: `frames N` (N redraws), `down KEY`, `up KEY`, `key KEY [FRAMES]` (down, hold
//! FRAMES redraws (default 1), up), `click LABEL [FRAMES]` (mouse on the button of that label), `shot NAME` (hand the
//! current window frame to the caller). Keys: `enter space up down left right esc backspace f1`..`f12`, or one character.

use crate::app::{App, Flow};
use crate::frame::Frame;
use crate::input::{Input, Key};
use crate::present::Presenter;
use crate::sim::{Painter, Sim};

/// One step of a script.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Step {
    /// An input event.
    Input(Input),
    /// Redraws to run.
    Frames(u32),
    /// A mouse click on a button, held for some redraws.
    Click(String, u32),
    /// A named snapshot of the window frame.
    Shot(String),
}

/// A key by name.
///
/// # Errors
/// A text for an unknown name.
pub fn key(name: &str) -> Result<Key, String> {
    let n = name.to_ascii_lowercase();
    Ok(match n.as_str() {
        "enter" | "return" => Key::Enter,
        "space" => Key::Space,
        "up" => Key::Up,
        "down" => Key::Down,
        "left" => Key::Left,
        "right" => Key::Right,
        "esc" | "escape" => Key::Escape,
        "backspace" => Key::Backspace,
        f if f.starts_with('f') && f.len() > 1 => {
            Key::F(f[1..].parse().ok().filter(|k| (1..=12).contains(k)).ok_or_else(|| format!("no key {name:?}"))?)
        }
        c if c.chars().count() == 1 => Key::Char(c.chars().next().unwrap_or(' ')),
        _ => return Err(format!("no key {name:?}")),
    })
}

fn count(w: Option<&str>, default: Option<u32>, what: &str) -> Result<u32, String> {
    match w {
        None => default.ok_or_else(|| format!("{what}: a number is needed")),
        Some(s) => s.parse().map_err(|_| format!("{what}: {s:?} is not a number")),
    }
}

fn step(words: &[&str]) -> Result<Vec<Step>, String> {
    let arg = |n: usize| words.get(n).copied().ok_or_else(|| format!("{}: an argument is needed", words[0]));
    Ok(match words[0] {
        "frames" => vec![Step::Frames(count(Some(arg(1)?), None, "frames")?)],
        "down" => vec![Step::Input(Input::KeyDown(key(arg(1)?)?))],
        "up" => vec![Step::Input(Input::KeyUp(key(arg(1)?)?))],
        "key" => {
            let k = key(arg(1)?)?;
            vec![
                Step::Input(Input::KeyDown(k)),
                Step::Frames(count(words.get(2).copied(), Some(1), "key")?),
                Step::Input(Input::KeyUp(k)),
            ]
        }
        "click" => vec![Step::Click(arg(1)?.to_owned(), count(words.get(2).copied(), Some(1), "click")?)],
        "shot" => vec![Step::Shot(arg(1)?.to_owned())],
        other => return Err(format!("unknown step {other:?} (frames, down, up, key, click, shot)")),
    })
}

/// Parses a script; the error names the line.
///
/// # Errors
/// The first bad line, as `line N: ...`.
pub fn parse(text: &str) -> Result<Vec<Step>, String> {
    let mut out = Vec::new();
    for (i, line) in text.lines().enumerate() {
        let words: Vec<&str> = line.split('#').next().unwrap_or("").split_whitespace().collect();
        if !words.is_empty() {
            out.extend(step(&words).map_err(|e| format!("line {}: {e}", i + 1))?);
        }
    }
    Ok(out)
}

fn frames<S: Sim, P: Painter>(app: &mut App<S, P>, p: &mut dyn Presenter, n: u32) -> Result<(), String> {
    for _ in 0..n {
        app.tick()?;
        app.render(p)?;
    }
    Ok(())
}

/// Runs the steps on the loop with a presenter; `shot` receives each named snapshot. Returns early on a close.
///
/// # Errors
/// The first failure of the emulator side, the presenter or an unknown button label.
pub fn run<S: Sim, P: Painter>(
    app: &mut App<S, P>,
    p: &mut dyn Presenter,
    steps: &[Step],
    shot: &mut dyn FnMut(&str, &Frame),
) -> Result<(), String> {
    app.render(p)?;
    for s in steps {
        match s {
            Step::Input(i) => {
                if app.on_input(*i)? == Flow::Exit {
                    return Ok(());
                }
                app.render(p)?;
            }
            Step::Frames(n) => frames(app, p, *n)?,
            Step::Click(label, hold) => {
                let (x, y) = app.button_centre(label).ok_or_else(|| format!("no button {label:?}"))?;
                app.on_input(Input::MouseDown(x, y))?;
                frames(app, p, *hold)?;
                app.on_input(Input::MouseUp(x, y))?;
                app.render(p)?;
            }
            Step::Shot(name) => shot(name, &app.window_frame()),
        }
    }
    Ok(())
}
