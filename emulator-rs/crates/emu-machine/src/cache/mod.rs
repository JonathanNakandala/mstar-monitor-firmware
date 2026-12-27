//! The boot snapshot cache (`docs/snapshot_cache.md`): a boot of the same image on the same board to the same
//! point is run once and kept as a snapshot, so later runs restore it instead of running 100 to 300 million
//! instructions again. A speed-up only: a restored machine is bit-identical to a freshly booted one (tests compare
//! snapshots byte for byte), and any doubt (no file, bad checksum, other emulator build, failed restore) is a real boot.
//!
//! Files live in a git-ignored directory (`.emu-cache/` at the repository root, or `EMU_CACHE_DIR`), never in a tracked
//! one. `EMU_CACHE=off` turns it off everywhere, as does the coverage sink (`EMU_EXEC_DIR`); `EMU_CACHE_MAX_MB` sets the
//! size cap (default 2048); `EMU_CACHE_WAIT_S` bounds the wait for a boot another process has started on the same key
//! (default 120, 0 never waits; see `flight.rs`). The reference side of the differential tests does not use it
//! (it must not share code with the emulator).

mod flight;
#[cfg(test)]
mod flight_tests;
mod key;
mod store;
#[cfg(test)]
mod tests;

use crate::board::Board;
use crate::consts::{BOOT_LIMIT, Phase};
use crate::machine::Machine;
use emu_core::EmuResult;
use std::path::{Path, PathBuf};
use std::time::Duration;

const DEFAULT_CAP_MB: u64 = 2048;
/// Instructions both machines run after the target when a new entry is checked.
pub const CANARY_STEPS: u64 = 3_000_000;

/// Where a boot stops: part of the cache key.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum BootTarget {
    /// The entry of a boot phase (`Machine::run_to_phase`).
    Phase(Phase),
    /// The first arrival at one of the addresses, within `limit` instructions (`Machine::run_until`).
    Pc {
        /// Stop addresses.
        stops: Vec<u32>,
        /// Instruction budget.
        limit: u64,
    },
    /// The first call of the board's main loop (`Machine::main_loop`, which depends on the image's build), within `limit`.
    MainLoop {
        /// Instruction budget.
        limit: u64,
    },
    /// At least this many instructions (`Machine::step`).
    Steps(u64),
}

impl BootTarget {
    /// The first main-loop call (`hooks.main_loop` of the machine's own board, as for the image), default budget.
    pub const MAIN_LOOP: Self = Self::MainLoop { limit: BOOT_LIMIT };

    pub(crate) fn describe(&self) -> String {
        match self {
            Self::Phase(p) => format!("phase:{}", p.name()),
            Self::Pc { stops, limit } => format!("pc:{stops:x?}:limit {limit}"),
            Self::MainLoop { limit } => format!("main_loop:limit {limit}"),
            Self::Steps(n) => format!("steps:{n}"),
        }
    }

    fn run(&self, m: &mut Machine) -> EmuResult<()> {
        match self {
            Self::Phase(p) => m.run_to_phase(*p).map(drop),
            Self::Pc { stops, limit } => m.run_until(stops, *limit).map(drop),
            Self::MainLoop { limit } => m.main_loop().and_then(|at| m.run_until(&[at], *limit)).map(drop),
            Self::Steps(n) => m.step(*n).map(drop),
        }
    }
}

/// How a [`Booted`] machine came about.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Source {
    /// Restored from a cache file.
    Restored,
    /// Booted for real and written to the cache.
    Booted,
    /// Booted for real; the cache is off, has no directory or could not be written.
    Uncached,
}

/// A machine at the boot target.
pub struct Booted {
    /// The machine.
    pub machine: Machine,
    /// Restored or booted.
    pub source: Source,
}

/// A cache: a directory and a size cap, or nothing.
#[derive(Clone, Debug)]
pub struct Cache {
    dir: Option<PathBuf>,
    cap: u64,
    wait: Duration,
}

impl Cache {
    /// No caching: every boot is real.
    #[must_use]
    pub fn off() -> Self {
        Self { dir: None, cap: 0, wait: Duration::ZERO }
    }

    /// A cache in `dir` holding at most `cap_bytes`.
    #[must_use]
    pub fn at(dir: impl Into<PathBuf>, cap_bytes: u64) -> Self {
        Self { dir: Some(dir.into()), cap: cap_bytes, wait: flight::DEFAULT_WAIT }
    }

    /// The same cache with another bound on waiting for a boot another process has started (zero: never wait).
    #[must_use]
    pub fn with_wait(mut self, wait: Duration) -> Self {
        self.wait = wait;
        self
    }

    /// The environment's choice: off for `EMU_CACHE=off` (or `0`, `false`, `no`) or when no safe directory exists,
    /// else `EMU_CACHE_DIR` or `.emu-cache/` at the repository root, capped at `EMU_CACHE_MAX_MB` (default 2048).
    #[must_use]
    pub fn from_env() -> Self {
        // A restored boot runs nothing, so a coverage run (`EMU_EXEC_DIR`) has to boot for real.
        let off = std::env::var_os("EMU_EXEC_DIR").is_some()
            || std::env::var("EMU_CACHE")
                .is_ok_and(|v| matches!(v.to_ascii_lowercase().as_str(), "off" | "0" | "false" | "no"));
        let mb = std::env::var("EMU_CACHE_MAX_MB").ok().and_then(|v| v.parse().ok()).unwrap_or(DEFAULT_CAP_MB);
        match store::default_dir().filter(|_| !off) {
            Some(dir) => {
                let cache = Self::at(dir, mb.saturating_mul(1 << 20));
                match std::env::var("EMU_CACHE_WAIT_S").ok().and_then(|v| v.parse().ok()) {
                    Some(secs) => cache.with_wait(Duration::from_secs(secs)),
                    None => cache,
                }
            }
            None => Self::off(),
        }
    }

    /// The directory, if caching is on.
    #[must_use]
    pub fn dir(&self) -> Option<&Path> {
        self.dir.as_deref()
    }

    /// A machine of `board` on `image` at `target`: restored if this boot is cached, else booted and cached. The
    /// machine is the one [`Machine::from_board`] builds (strict table, no EEPROM, no events); a caller that needs
    /// anything else attached before the boot must boot for real.
    ///
    /// A boot that is not yet cached is checked before it is stored: a machine restored from its snapshot must run on
    /// exactly like the booted one for [`CANARY_STEPS`] more instructions. If it does not (state the snapshot does not
    /// hold, such as the mailbox responder's), nothing is stored, a marker says so, and every later call boots for real.
    ///
    /// # Errors
    /// What building the machine or a real boot returns (`Stuck`, an unknown register, a wrong image length).
    pub fn boot(&self, image: &[u8], board: &Board, target: &BootTarget) -> EmuResult<Booted> {
        let key = self.dir.as_ref().map(|_| key::derive(image, board, target)).transpose()?;
        self.boot_with(&|| Machine::from_board(image, board.clone()), key, target)
    }

    pub(crate) fn boot_with(
        &self,
        build: &dyn Fn() -> EmuResult<Machine>,
        key: Option<[u8; 32]>,
        target: &BootTarget,
    ) -> EmuResult<Booted> {
        let (Some(dir), Some(key)) = (&self.dir, key) else {
            return Self::real(build()?, target, Source::Uncached);
        };
        if store::refused(dir, &key) {
            return Self::real(build()?, target, Source::Uncached);
        }
        if let Some(hit) = Self::hit(dir, &key, build)? {
            return Ok(hit);
        }
        // Single flight: one of the processes that miss this key boots and stores, the others wait for its file.
        let claim = match flight::claim(dir, &key, self.wait) {
            flight::Flight::Claimed(claim) => Some(claim),
            flight::Flight::Ready | flight::Flight::TimedOut => None,
        };
        if claim.is_some() || self.wait > Duration::ZERO {
            // A holder may have stored (or refused) the key between our miss and now.
            if store::refused(dir, &key) {
                return Self::real(build()?, target, Source::Uncached);
            }
            if let Some(hit) = Self::hit(dir, &key, build)? {
                return Ok(hit);
            }
        }
        let mut booted = Self::real(build()?, target, Source::Booted)?.machine;
        let snapshot = booted.snapshot();
        if !Self::faithful(build, &mut booted, &snapshot) {
            store::refuse(dir, &key);
            return Self::real(build()?, target, Source::Uncached);
        }
        // The booted machine ran on for the check: hand out what a later hit will get, a fresh machine restored.
        let mut machine = build()?;
        machine.restore(&snapshot)?;
        let stored = store::write(dir, &key, &snapshot, self.cap).is_ok();
        Ok(Booted { machine, source: if stored { Source::Booted } else { Source::Uncached } })
    }

    /// The stored boot of `key`, restored, if there is one that checks and restores.
    fn hit(dir: &Path, key: &[u8; 32], build: &dyn Fn() -> EmuResult<Machine>) -> EmuResult<Option<Booted>> {
        let Some(bytes) = store::read(dir, key) else { return Ok(None) };
        let mut machine = build()?;
        Ok(machine.restore(&bytes).is_ok().then_some(Booted { machine, source: Source::Restored }))
    }

    /// The canary: the booted machine (advanced by [`CANARY_STEPS`], so it is not at the target afterwards) and a fresh
    /// machine restored from `snapshot` must have identical snapshots after the same further instructions.
    fn faithful(build: &dyn Fn() -> EmuResult<Machine>, reference: &mut Machine, snapshot: &[u8]) -> bool {
        let Ok(mut probe) = build() else { return false };
        probe.restore(snapshot).is_ok()
            && reference.step(CANARY_STEPS).is_ok()
            && probe.step(CANARY_STEPS).is_ok()
            && reference.snapshot() == probe.snapshot()
    }

    fn real(mut machine: Machine, target: &BootTarget, source: Source) -> EmuResult<Booted> {
        target.run(&mut machine)?;
        Ok(Booted { machine, source })
    }
}

/// [`Cache::boot`] on the environment's cache ([`Cache::from_env`]); the call the test helpers make.
///
/// # Errors
/// As [`Cache::boot`].
pub fn boot_cached(image: &[u8], board: &Board, target: &BootTarget) -> EmuResult<Booted> {
    Cache::from_env().boot(image, board, target)
}

/// The machine of [`boot_cached`] for the embedded board `board`: what the test helpers call in place of
/// `Machine::from_board` plus a run to the boot target.
///
/// # Errors
/// `InvalidArgument` for an unknown board id; otherwise as [`Cache::boot`].
pub fn booted(image: &[u8], board: &str, target: &BootTarget) -> EmuResult<Machine> {
    Ok(boot_cached(image, &crate::board::embedded(board)?, target)?.machine)
}
