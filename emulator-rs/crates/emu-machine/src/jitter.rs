//! Seeded schedule jitter: varies how fast the timer, the application and the PM 8051 run against each other.
//! Off unless [`Machine::set_jitter`] is called; a machine without it behaves exactly as before.
//!
//! * The timer: each tick period is drawn from `tick_min..=tick_max` application instructions, so the interrupt lands at
//!   a different instruction each time.
//! * The PM (boards with a PM link): instead of catching up at ticks at the profile's fixed ratio, it is given time in
//!   slices of `1..=slice_max` application instructions, at `pm_per_kilo` PM instructions per 1000 application
//!   instructions, varied by `wobble` percent per slice. With probability `stall_permille` a slice gives it nothing
//!   (the PM is held up; the time is lost). After the first doorbell it starts `start_delay` instructions late. Time the
//!   application spends in a skipped `delay_ms` is given to the PM too, ending the slice at once.
//!
//! The same configuration (seed included) on the same machine state gives the same run. The state is build
//! configuration, not part of a snapshot: set it again after a restore.

use crate::machine::Machine;

/// What to vary. All counts are application instructions unless named otherwise.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct JitterConfig {
    /// Seed of the schedule.
    pub seed: u64,
    /// Shortest tick period.
    pub tick_min: u32,
    /// Longest tick period.
    pub tick_max: u32,
    /// PM instructions per 1000 application instructions (the default profile ratio 2 is 500).
    pub pm_per_kilo: u32,
    /// Per-slice variation of the PM rate, percent (0 to 100).
    pub wobble: u32,
    /// Longest slice between two PM catch-ups.
    pub slice_max: u32,
    /// Chance per thousand that a slice gives the PM no time.
    pub stall_permille: u32,
    /// Delay between the first doorbell and the PM's first instruction.
    pub start_delay: u32,
}

/// The running state.
#[derive(Clone, Debug)]
pub(crate) struct Jitter {
    pub(crate) cfg: JitterConfig,
    rng: u64,
    next_slice: u64,
    last: u64,
    delayed_seen: u64,
    /// PM instructions owed, in thousandths (negative while the start delay runs).
    credit: i64,
    started: bool,
    granted: u64,
}

impl Jitter {
    fn new(cfg: JitterConfig, icount: u64, delayed: u64) -> Self {
        Self {
            cfg,
            rng: cfg.seed,
            next_slice: icount,
            last: icount,
            delayed_seen: delayed,
            credit: 0,
            started: false,
            granted: 0,
        }
    }

    /// `SplitMix64`.
    fn draw(&mut self) -> u64 {
        self.rng = self.rng.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.rng;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    fn range(&mut self, lo: u32, hi: u32) -> u32 {
        let span = u64::from(hi.saturating_sub(lo)) + 1;
        lo + (self.draw() % span) as u32
    }

    /// The next tick period.
    pub(crate) fn tick_period(&mut self) -> u64 {
        let (lo, hi) = (self.cfg.tick_min.max(1), self.cfg.tick_max);
        u64::from(self.range(lo, hi.max(lo)))
    }

    /// Whether the slice is over: its length has run, or a `delay_ms` was skipped.
    fn due(&self, icount: u64, delayed: u64) -> bool {
        icount >= self.next_slice || delayed != self.delayed_seen
    }

    /// Ends the slice at `icount` and returns the PM instructions to run now. `active` is false until the application
    /// has rung the doorbell; `delayed` is the running total of ticks skipped in `delay_ms`.
    pub(crate) fn slice(&mut self, icount: u64, delayed: u64, active: bool) -> u64 {
        let ran = icount.saturating_sub(self.last);
        let skipped = delayed.saturating_sub(self.delayed_seen);
        (self.last, self.delayed_seen) = (icount, delayed);
        let len = self.range(1, self.cfg.slice_max.max(1));
        self.next_slice = icount + u64::from(len);
        if !active {
            return 0;
        }
        if !self.started {
            self.started = true;
            self.credit = -(i64::from(self.cfg.start_delay) * i64::from(self.cfg.pm_per_kilo));
            return 0;
        }
        let wobble = self.cfg.wobble.min(100);
        let factor = u64::from(self.range(100 - wobble, 100 + wobble));
        if self.range(0, 999) < self.cfg.stall_permille {
            return 0;
        }
        let mean_tick = u64::midpoint(self.cfg.tick_min.into(), self.cfg.tick_max.into());
        let ap = ran.saturating_add(skipped.saturating_mul(mean_tick));
        let milli = ap.saturating_mul(u64::from(self.cfg.pm_per_kilo)).saturating_mul(factor) / 100;
        self.credit = self.credit.saturating_add(i64::try_from(milli).unwrap_or(i64::MAX));
        let owed = u64::try_from(self.credit / 1000).unwrap_or(0);
        if owed > 0 {
            self.credit -= (owed * 1000) as i64;
        }
        self.granted += owed;
        owed
    }
}

impl Machine {
    /// Turns schedule jitter on (or, with `None`, off) from the current instruction on.
    pub fn set_jitter(&mut self, cfg: Option<JitterConfig>) {
        let delayed = self.shared.delayed.get();
        self.jitter = cfg.map(|c| Jitter::new(c, self.cpu.icount, delayed));
    }

    /// PM instructions the jittered schedule has granted so far; `None` without jitter.
    #[must_use]
    pub fn jitter_pm_granted(&self) -> Option<u64> {
        self.jitter.as_ref().map(|j| j.granted)
    }

    /// The instructions to the next tick event.
    pub(crate) fn tick_period(&mut self) -> u64 {
        let fixed = self.board.interrupt.instructions_per_tick;
        self.jitter.as_mut().map_or(fixed, Jitter::tick_period)
    }

    /// Called at the top of a run pass: the PM's slice under jitter.
    pub(crate) fn jitter_step(&mut self) {
        let icount = self.cpu.icount;
        let delayed = self.shared.delayed.get();
        if let Some(d) = self.dell_pm.as_mut() {
            d.take_reset(icount);
        }
        let Some(j) = self.jitter.as_mut().filter(|j| j.due(icount, delayed)) else { return };
        let active = self.pm_link.as_ref().is_some_and(|l| l.shared.activated.get())
            || self.dell_pm.as_ref().is_some_and(|d| d.core().is_some());
        let n = j.slice(icount, delayed, active);
        if let Some(l) = self.pm_link.as_mut().filter(|_| active) {
            l.grant(icount, n);
        }
        if let Some(d) = self.dell_pm.as_mut().filter(|_| active) {
            d.run(n);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{Jitter, JitterConfig};

    const CFG: JitterConfig = JitterConfig {
        seed: 7,
        tick_min: 100,
        tick_max: 300,
        pm_per_kilo: 500,
        wobble: 0,
        slice_max: 1,
        stall_permille: 0,
        start_delay: 0,
    };

    #[test]
    fn the_same_seed_gives_the_same_periods_within_the_range() {
        let periods = || {
            let mut j = Jitter::new(CFG, 0, 0);
            (0..64).map(|_| j.tick_period()).collect::<Vec<_>>()
        };
        let a = periods();
        assert_eq!(a, periods());
        assert!(a.iter().all(|p| (100..=300).contains(p)) && a.iter().any(|p| *p != a[0]));
    }

    #[test]
    fn the_pm_gets_its_rate_from_instructions_and_from_skipped_delays() {
        let mut j = Jitter::new(CFG, 0, 0);
        assert_eq!(j.slice(10, 0, false), 0, "no time before the doorbell");
        assert_eq!(j.slice(20, 0, true), 0, "the starting slice");
        assert_eq!(j.slice(1021, 0, true), 500, "1001 instructions at 500 per 1000, half carried");
        assert_eq!(j.slice(1022, 0, true), 1);
        assert_eq!(j.slice(1022, 3, true), 300, "3 skipped ticks of mean 200");
    }

    #[test]
    fn a_skipped_delay_ends_the_slice() {
        let mut j = Jitter::new(JitterConfig { slice_max: 1000, ..CFG }, 0, 0);
        j.slice(0, 0, true);
        assert!(!j.due(0, 0));
        assert!(j.due(0, 1));
    }

    #[test]
    fn a_start_delay_and_a_stall_give_nothing() {
        let mut j = Jitter::new(JitterConfig { start_delay: 100, ..CFG }, 0, 0);
        assert_eq!(j.slice(0, 0, true), 0);
        assert_eq!(j.slice(80, 0, true), 0);
        assert_eq!(j.slice(120, 0, true), 10);
        let mut s = Jitter::new(JitterConfig { stall_permille: 1000, ..CFG }, 0, 0);
        s.slice(0, 0, true);
        assert_eq!(s.slice(5000, 0, true), 0);
    }
}
