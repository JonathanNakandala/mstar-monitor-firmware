//! The PM scenarios of Python `pm.py`: a button held while the main CPU runs, a standby request, a power wake. Window
//! sizes are parameters, so a differential test can use short ones.

use crate::pm::{BOOT, MAIN_WOKEN, POWER_STATE, Pm, STANDBY_WAIT, Seen};
use emu_core::EmuResult;

/// How many instructions each phase of a scenario runs.
#[derive(Clone, Copy, Debug)]
pub struct Windows {
    /// Boot.
    pub boot: u64,
    /// The idle window before a button is pressed or standby is requested.
    pub idle: u64,
    /// The window with the button held (or after the standby request).
    pub held: u64,
    /// Running to the standby wait in `power_wake`.
    pub to_wait: u64,
    /// The waiting window in `power_wake`.
    pub waiting: u64,
    /// The window after the power press in `power_wake`.
    pub woken: u64,
}

impl Default for Windows {
    fn default() -> Self {
        Self {
            boot: BOOT,
            idle: 10_000_000,
            held: 20_000_000,
            to_wait: 10_000_000,
            waiting: 3_000_000,
            woken: 30_000_000,
        }
    }
}

/// The buttons the scenarios press, in the Python order (`pm.BUTTONS`).
pub const BUTTONS: [&str; 3] = ["power", "ladder 0", "ladder 1"];

/// The main CPU is taken to be running and a button is held.
///
/// # Errors
/// Whatever the core stops with.
pub fn running_main_cpu(flash: &[u8], button: &str, w: Windows) -> EmuResult<Seen> {
    running_main_cpu_on(&mut Pm::new(flash)?, button, w)
}

/// [`running_main_cpu`] on a CPU the caller made (to install a log first).
///
/// # Errors
/// Whatever the core stops with.
pub fn running_main_cpu_on(pm: &mut Pm, button: &str, w: Windows) -> EmuResult<Seen> {
    pm.boot(w.boot)?;
    pm.watch("idle", w.idle, None, &[])?;
    let known = pm.writes();
    pm.press(button)?;
    pm.watch(&format!("{button} held while the main CPU should run"), w.held, Some(&known), &[])
}

/// The main CPU writes 2 to the power state byte.
///
/// # Errors
/// Whatever the core stops with.
pub fn standby_request(flash: &[u8], w: Windows) -> EmuResult<Seen> {
    standby_request_on(&mut Pm::new(flash)?, w)
}

/// [`standby_request`] on a CPU the caller made (to install a log first).
///
/// # Errors
/// Whatever the core stops with.
pub fn standby_request_on(pm: &mut Pm, w: Windows) -> EmuResult<Seen> {
    pm.boot(w.boot)?;
    pm.watch("idle", w.idle, None, &[])?;
    let known = pm.writes();
    pm.poke(POWER_STATE, 2)?;
    pm.watch("main CPU asks for standby", w.idle, Some(&known), &[])
}

/// Power pressed while the 8051 waits in standby, entered at the wait itself.
///
/// # Errors
/// Whatever the core stops with.
pub fn power_wake(flash: &[u8], w: Windows) -> EmuResult<Seen> {
    power_wake_on(&mut Pm::new(flash)?, w)
}

/// [`power_wake`] on a CPU the caller made (to install a log first).
///
/// # Errors
/// Whatever the core stops with.
pub fn power_wake_on(pm: &mut Pm, w: Windows) -> EmuResult<Seen> {
    pm.boot(w.boot)?;
    pm.core.pc = STANDBY_WAIT;
    pm.core.run(w.to_wait)?;
    pm.watch("waiting", w.waiting, None, &[])?;
    let known = pm.writes();
    pm.press("power")?;
    pm.watch("power pressed in standby", w.woken, Some(&known), &[MAIN_WOKEN])
}

/// All five, in the Python order of `pm.scenarios`.
///
/// # Errors
/// Whatever the core stops with.
pub fn scenarios(flash: &[u8], w: Windows) -> EmuResult<Vec<Seen>> {
    let mut out = Vec::new();
    for b in BUTTONS {
        out.push(running_main_cpu(flash, b, w)?);
    }
    out.push(standby_request(flash, w)?);
    out.push(power_wake(flash, w)?);
    Ok(out)
}
