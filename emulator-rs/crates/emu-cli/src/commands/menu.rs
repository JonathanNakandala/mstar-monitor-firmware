//! `emu menu`: button presses with the OSD, followed along the event path.
//!
//! The machine runs in learn mode from an empty table (opening a window touches display registers the table does not
//! list), boots to the first main-loop call, runs 2,000 ticks, then for each press holds the key for 300 ticks and
//! releases it for 3,000 (`Session::set_key`). Seven firmware functions are hooked; per press the output line has the
//! functions entered in first-entry order, the sorted first arguments of the key code map, the UI state byte and how the
//! run ended. One JSON line per press, with the keys and the compact form of the Python `MenuPress` model, so the output
//! of both emulators can be compared as text. The registers touched go to `--write-registers`.

use crate::cli::{Image, Signal};
use crate::cli_scenario::SignalRows;
use crate::commands::learn;
use crate::errors::usage;
use crate::exec::stop;
use clap::Args;
use emu_core::EmuResult;
use emu_devices::inputsignal::displayport_4k60;
use emu_machine::{BOOT_LIMIT, Machine, RunEnd, Session};
use serde_json::json;
use std::cell::RefCell;
use std::path::PathBuf;
use std::rc::Rc;

/// Listing label plus 0x3800, in the order the buttons note gives.
const PATH: [(&str, u32); 7] = [
    ("main-loop handler", 0x25_A608),
    ("key scan", 0x26_66EF),
    ("window key lookup", 0x28_4958),
    ("lock filter", 0x25_9C5D),
    ("key down", 0x28_4A73),
    ("key code map", 0x28_4BE2),
    ("message pump", 0x28_4B2C),
];
/// Index of "key code map" in [`PATH`].
const KEY_CODE_MAP: usize = 5;
/// The OSD UI state byte.
const UI_STATE: u32 = 0x46_E088;
/// Ticks run before the first press, the key held, and the wait after the release.
const SETTLE: u32 = 2000;
const HELD: u32 = 300;
const RELEASED: u32 = 3000;

/// The buttons: canonical name and the key bit.
const BUTTONS: [(&str, u32); 5] =
    [("button 1", 0x20), ("menu", 0x10), ("exit", 0x02), ("button 2", 0x04), ("button 3", 0x08)];

/// `emu menu`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name. Writes only the file given with `--write-registers`.")]
pub struct MenuArgs {
    /// Image (the Python run used the patched image with the noop module: `--patch` a file holding both; `--registers`
    /// is the table to start learning from, default empty).
    #[command(flatten)]
    pub image: Image,
    /// Buttons in order, comma separated: menu, exit, button1, button2, button3.
    #[arg(long, value_delimiter = ',', default_value = "menu,menu,button2,exit")]
    pub press: Vec<String>,
    /// Plug in a simple source after the boot.
    #[arg(long, value_enum)]
    pub signal: Option<Signal>,
    /// Scenario rows as the input signal.
    #[command(flatten)]
    pub rows: SignalRows,
    /// Write the registers used, as a table for `--registers`, to this file.
    #[arg(long, value_name = "FILE")]
    pub write_registers: Option<PathBuf>,
    /// Give up the boot after this many instructions.
    #[arg(long, default_value_t = BOOT_LIMIT)]
    pub limit: u64,
}

/// The button of a name as typed.
fn button(name: &str) -> anyhow::Result<(&'static str, u32)> {
    let key: String = name.chars().filter(|c| !matches!(c, ' ' | '_' | '-')).collect::<String>().to_lowercase();
    BUTTONS
        .iter()
        .find(|(canonical, _)| canonical.replace(' ', "") == key)
        .copied()
        .ok_or_else(|| usage(format!("unknown button {name:?}; buttons: menu, exit, button1, button2, button3")))
}

/// How a run ended, as the Python `Session.run` string.
fn ended(r: EmuResult<RunEnd>) -> (String, bool) {
    match r {
        Ok(RunEnd::Time) => ("time".to_owned(), true),
        Ok(RunEnd::Standby) => ("standby".to_owned(), false),
        Err(e) => (format!("{e}"), false),
    }
}

/// What the hooks saw: (index into [`PATH`], r3) per entry.
type Seen = Rc<RefCell<Vec<(usize, u32)>>>;

fn hook(m: &mut Machine) -> Seen {
    let seen: Seen = Rc::default();
    for (i, (_, address)) in PATH.iter().enumerate() {
        let seen = Rc::clone(&seen);
        m.add_call_hook(*address, move |regs, _| {
            seen.borrow_mut().push((i, regs[3]));
            Ok(0)
        });
    }
    seen
}

fn json_line(name: &str, seen: &[(usize, u32)], ui_state: u8, ended: &str) -> String {
    let mut ran: Vec<&str> = Vec::new();
    for (i, _) in seen {
        let name = PATH.get(*i).map_or("", |p| p.0);
        if !ran.contains(&name) {
            ran.push(name);
        }
    }
    let mut keys: Vec<u32> = seen.iter().filter(|(i, _)| *i == KEY_CODE_MAP).map(|(_, a)| *a).collect();
    keys.sort_unstable();
    keys.dedup();
    format!(
        "{{\"button\":{},\"ran\":{},\"key_indexes\":{},\"ui_state\":{ui_state},\"ended\":{}}}",
        json!(name),
        json!(ran),
        json!(keys),
        json!(ended)
    )
}

/// Runs the command.
pub fn run(a: &MenuArgs) -> anyhow::Result<u8> {
    let presses = a.press.iter().map(|n| button(n)).collect::<anyhow::Result<Vec<_>>>()?;
    a.rows.check()?;
    let mut m = learn::machine(&a.image)?;
    m.main_loop().and_then(|at| m.run_until(&[at], a.limit)).map_err(|e| stop(&m, e))?;
    if let Some(Signal::Dp4k60) = a.signal {
        m.attach_signal(&displayport_4k60());
    }
    a.rows.attach(&mut m)?;
    let mut session = Session::attach(&mut m, true).map_err(|e| stop(&m, e))?;
    let seen = hook(&mut m);
    // Python ignores how the settle run ended (a stop shows in the first press).
    let _ = session.run(&mut m, SETTLE);
    for (name, key) in presses {
        seen.borrow_mut().clear();
        session.set_key(key);
        let (mut how, ok) = ended(session.run(&mut m, HELD));
        session.set_key(0);
        if ok {
            how = ended(session.run(&mut m, RELEASED)).0;
        }
        let ui = m.read_memory(UI_STATE, 1).ok().and_then(|b| b.first().copied()).unwrap_or(0);
        println!("{}", json_line(name, &seen.borrow(), ui, &how));
    }
    for (_, address) in PATH {
        m.remove_hook(address);
    }
    session.close(&mut m);
    if let Some(path) = &a.write_registers {
        learn::write_table(&m, path)?;
    }
    Ok(0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn button_names_are_forgiving_and_canonical() {
        for (typed, want) in
            [("menu", "menu"), ("Button2", "button 2"), ("button 3", "button 3"), ("button_1", "button 1")]
        {
            assert_eq!(button(typed).unwrap().0, want);
        }
        assert!(button("power").is_err());
        assert_eq!(button("exit").unwrap().1, 0x02);
    }

    #[test]
    fn the_line_has_the_python_key_order_and_compact_form() {
        let seen = [(0, 1), (5, 9), (1, 2), (5, 3), (5, 9), (0, 1)];
        assert_eq!(
            json_line("menu", &seen, 8, "time"),
            r#"{"button":"menu","ran":["main-loop handler","key code map","key scan"],"key_indexes":[3,9],"ui_state":8,"ended":"time"}"#
        );
    }
}
