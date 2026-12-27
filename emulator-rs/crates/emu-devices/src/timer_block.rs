//! The on-chip timer of the `0x2C00` bank at `0xa0005840`: a one-shot / free-run up counter with a 32-bit
//! limit and a match flag, clocked by virtual time. Opt-in: a machine without this port keeps the constant
//! `fixed_reads` answer at `0xa0005844`.
//!
//! Register layout (CPU offsets from the base; each 16-bit register sits in a 4-byte slot):
//!
//! | Offset | Register | Grade |
//! |---|---|---|
//! | `0x00` | control: bit 0 free-run, bit 1 one-shot trigger | [C] trigger (Dell loader), [I] free-run (driver code) |
//! | `0x04` | status: bit 0 match, read only | [C] |
//! | `0x08`, `0x0c` | limit, low and high half | [C] |
//! | `0x10`, `0x14` | counter, low and high half, read only | [I] (driver code; no firmware read seen) |
//!
//! "Driver code" is driver code for another `MStar` chip.
//!
//! The counter runs at 12 MHz [I]: the loader's delay routine multiplies its microsecond argument by 12. Virtual time
//! is the instruction count: `instructions_per_ms` instructions are one millisecond, the same convention as the tick
//! (`interrupt.instructions_per_tick`). Host time is never used. No interrupt is modelled; no firmware enables one.

use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// The instance the Dell and LG loaders use.
pub const DELAY_TIMER_BASE: u32 = 0xA000_5840;
/// Bytes one timer owns.
pub const TIMER_SPAN: u32 = 0x18;
/// Counts per millisecond at 12 MHz.
pub const COUNTS_PER_MS: u64 = 12_000;
/// One-shot triggers kept in the log.
const LOG_LIMIT: usize = 4096;

const CONTROL: u32 = 0x00;
const STATUS: u32 = 0x04;
const LIMIT_LOW: u32 = 0x08;
const LIMIT_HIGH: u32 = 0x0C;
const FREE_RUN: u16 = 1;
const TRIGGER: u16 = 2;

/// Virtual time in instructions, written by whoever runs the CPU.
pub type TimerClock = Rc<Cell<u64>>;

/// One one-shot delay the firmware asked for.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Delay {
    /// Clock at the trigger write.
    pub start: u64,
    /// Programmed limit in timer counts.
    pub limit: u32,
    /// Clock at the first status read that returned the match.
    pub seen: Option<u64>,
}

/// What a snapshot keeps of a timer: the registers and the clock value at which the count started.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TimerState {
    /// Control register.
    pub control: u16,
    /// Limit registers.
    pub limit: u32,
    /// Start of the running count; `None` while stopped.
    pub started: Option<u64>,
}

/// One timer.
#[derive(Debug)]
pub struct TimerBlock {
    base: u32,
    clock: TimerClock,
    instructions_per_ms: u64,
    control: u16,
    limit: u32,
    /// Clock at the start of the running count; `None` while stopped.
    started: Option<u64>,
    delays: Vec<Delay>,
}

impl TimerBlock {
    /// A stopped timer at `base` on `clock`.
    ///
    /// # Errors
    /// `InvalidArgument` if `instructions_per_ms` is 0.
    pub fn new(base: u32, clock: TimerClock, instructions_per_ms: u64) -> EmuResult<Self> {
        if instructions_per_ms == 0 {
            return Err(EmuError::InvalidArgument("timer: 0 instructions per millisecond".into()));
        }
        Ok(Self { base, clock, instructions_per_ms, control: 0, limit: 0, started: None, delays: Vec::new() })
    }

    /// The registers and the running count.
    #[must_use]
    pub fn state(&self) -> TimerState {
        TimerState { control: self.control, limit: self.limit, started: self.started }
    }

    /// Puts a saved state back; the delay log (diagnostic only) starts again.
    pub fn set_state(&mut self, s: TimerState) {
        (self.control, self.limit, self.started) = (s.control, s.limit, s.started);
        self.delays.clear();
    }

    /// The one-shot delays triggered so far (the first 4096).
    #[must_use]
    pub fn delays(&self) -> &[Delay] {
        &self.delays
    }

    /// Counts since the start, 0 while stopped.
    fn elapsed(&self) -> u64 {
        let Some(start) = self.started else { return 0 };
        let insns = self.clock.get().saturating_sub(start);
        let counts = u128::from(insns) * u128::from(COUNTS_PER_MS) / u128::from(self.instructions_per_ms);
        u64::try_from(counts).unwrap_or(u64::MAX)
    }

    /// Whether the counter has reached the limit since it was started.
    #[must_use]
    pub fn matched(&self) -> bool {
        self.started.is_some() && self.elapsed() >= u64::from(self.limit)
    }

    /// The counter: one-shot stops at the limit, free-run rolls over after it.
    #[must_use]
    pub fn count(&self) -> u32 {
        let n = self.elapsed();
        let limit = u64::from(self.limit);
        let v = if self.control & FREE_RUN != 0 { n % (limit + 1) } else { n.min(limit) };
        u32::try_from(v).unwrap_or(u32::MAX)
    }

    fn register(&self, offset: u32) -> u16 {
        match offset {
            CONTROL => self.control,
            STATUS => u16::from(self.matched()),
            LIMIT_LOW => self.limit as u16,
            LIMIT_HIGH => (self.limit >> 16) as u16,
            0x10 => self.count() as u16,
            0x14 => (self.count() >> 16) as u16,
            _ => 0,
        }
    }

    fn set_register(&mut self, offset: u32, value: u16) {
        match offset {
            CONTROL => self.set_control(value),
            LIMIT_LOW => self.limit = self.limit & 0xFFFF_0000 | u32::from(value),
            LIMIT_HIGH => self.limit = self.limit & 0xFFFF | u32::from(value) << 16,
            _ => {}
        }
    }

    /// A write with the trigger bit restarts the count (the firmware sets it with a read-modify-write each time); setting
    /// free-run starts it if stopped; clearing both stops it.
    fn set_control(&mut self, value: u16) {
        self.control = value;
        if value & TRIGGER != 0 {
            let start = self.clock.get();
            self.started = Some(start);
            if self.delays.len() < LOG_LIMIT {
                self.delays.push(Delay { start, limit: self.limit, seen: None });
            }
        } else if value & FREE_RUN != 0 {
            self.started.get_or_insert(self.clock.get());
        } else {
            self.started = None;
        }
    }

    fn check(&self, addr: u32, size: u32) -> EmuResult<u32> {
        let offset = addr.wrapping_sub(self.base);
        if !matches!(size, 1 | 2 | 4) || offset.checked_add(size).is_none_or(|end| end > TIMER_SPAN) {
            return Err(EmuError::InvalidArgument(format!("timer: access of {size} bytes at {addr:#x}")));
        }
        Ok(offset)
    }

    /// Loads `size` bytes at absolute address `addr`; the upper half of each 4-byte slot reads 0.
    ///
    /// # Errors
    /// `InvalidArgument` outside the timer.
    pub fn load(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let offset = self.check(addr, size)?;
        let mut value = 0;
        for i in 0..size {
            let at = offset + i;
            let byte = if at & 2 == 0 { u32::from(self.register(at & !3)) >> (8 * (at & 1)) & 0xFF } else { 0 };
            value |= byte << (8 * i);
        }
        if offset == STATUS && value & 1 != 0 {
            let now = self.clock.get();
            if let Some(d) = self.delays.last_mut() {
                d.seen.get_or_insert(now);
            }
        }
        Ok(value)
    }

    /// Stores `size` bytes at absolute address `addr`.
    ///
    /// # Errors
    /// `InvalidArgument` outside the timer.
    pub fn store(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let offset = self.check(addr, size)?;
        // Whole registers are written once, so a half-word trigger starts the count once.
        for slot in (0..TIMER_SPAN).step_by(4) {
            let mut new = u32::from(self.register(slot));
            let mut touched = false;
            for i in 0..size {
                let at = offset + i;
                if at & !1 == slot {
                    let shift = 8 * (at & 1);
                    new = new & !(0xFF << shift) | (value >> (8 * i) & 0xFF) << shift;
                    touched = true;
                }
            }
            if touched {
                self.set_register(slot, new as u16);
            }
        }
        Ok(())
    }
}

/// The timer as a port of the register file (it serves its bytes before the strict table and the `fixed_reads` rule).
pub struct TimerPort(pub Rc<RefCell<TimerBlock>>);

impl MmioPort for TimerPort {
    fn owns(&self, addr: u32) -> bool {
        addr.wrapping_sub(self.0.borrow().base) < TIMER_SPAN
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow_mut().load(addr, size)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().store(addr, size, value)
    }
}
