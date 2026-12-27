//! `--timer-model` (`docs/timer.md`): every machine the CLI loader builds gets the counting delay timer
//! instead of the constant answer at `0xa0005844`. Off by default. The boot snapshot cache is not used with it.

use std::sync::atomic::{AtomicBool, Ordering};

/// The global flags that change how every machine of a run behaves.
#[derive(clap::Args, Debug, Clone, Copy, Default)]
pub struct ModelArgs {
    #[command(flatten)]
    pub delivery: crate::delivery_flag::DeliveryArgs,
    /// Let the delay timer count. Without this, short waits end at once. Not for `serve`, `test` and `discover`.
    #[arg(long, global = true)]
    pub timer_model: bool,
    /// Stop the run when the firmware does not feed its watchdog in time (implies `--timer-model`).
    #[arg(long, global = true)]
    pub watchdog: bool,
}

static ON: AtomicBool = AtomicBool::new(false);
static WATCHDOG: AtomicBool = AtomicBool::new(false);

/// Remembers the flags of this run (called once from `main`).
pub fn set(timer: bool, watchdog: bool) {
    ON.store(timer || watchdog, Ordering::Relaxed);
    WATCHDOG.store(watchdog, Ordering::Relaxed);
}

/// Whether `--watchdog` was given.
pub fn watchdog() -> bool {
    WATCHDOG.load(Ordering::Relaxed)
}

/// Whether the flag was given.
pub fn on() -> bool {
    ON.load(Ordering::Relaxed)
}

/// Refuses the flag on a path that builds its machine elsewhere, instead of ignoring it.
pub fn refuse(path: &str) -> anyhow::Result<()> {
    if on() {
        Err(crate::errors::usage(format!("--timer-model and --watchdog are not supported by {path}")))
    } else {
        Ok(())
    }
}
