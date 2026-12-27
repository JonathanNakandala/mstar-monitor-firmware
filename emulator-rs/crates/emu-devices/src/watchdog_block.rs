//! The watchdog of the `0x2C00` bank at `0xa0005800` (opt-in, `docs/watchdog.md`): a period in 12 MHz counts on virtual
//! time, restarted by the clear bit. It does not reset anything: once expired it stays expired and the run stops.
//!
//! | Offset | Register | Grade |
//! |---|---|---|
//! | `0x00` | write with bit 0 set restarts the count (a feed); reads 0 | [I] driver code for another `MStar` chip |
//! | `0x04`..`0x0c` | reset and interrupt registers: stored, not modelled | [U] |
//! | `0x10`, `0x14` | period, low and high half, in counts; 0 is off | [C] Dell writes 0, [I] unit |
//!
//! A write of either period half restarts the count.

use crate::timer_block::{COUNTS_PER_MS, TimerClock};
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// The Dell's watchdog block.
pub const WATCHDOG_BASE: u32 = 0xA000_5800;
/// Bytes the block owns.
pub const WATCHDOG_SPAN: u32 = 0x18;

const CLEAR: usize = 0;
const PERIOD_LOW: usize = 4;
const PERIOD_HIGH: usize = 5;

/// What a snapshot keeps.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct WatchdogState {
    /// The 16-bit registers in 4-byte slots, offsets `0x00` to `0x14`.
    pub regs: [u16; 6],
    /// Clock at which the period last went from 0 to nonzero.
    pub armed: u64,
    /// Clock at the last restart (period write or feed).
    pub restarted: u64,
    /// Feeds since armed.
    pub feeds: u64,
}

/// The watchdog.
#[derive(Debug)]
pub struct WatchdogBlock {
    clock: TimerClock,
    instructions_per_ms: u64,
    s: WatchdogState,
    /// Clock at which it expires; `u64::MAX` while off. Shared with the run loop, which stops there.
    deadline: Rc<Cell<u64>>,
}

impl WatchdogBlock {
    /// A watchdog that is off.
    ///
    /// # Errors
    /// `InvalidArgument` if `instructions_per_ms` is 0.
    pub fn new(clock: TimerClock, instructions_per_ms: u64) -> EmuResult<Self> {
        if instructions_per_ms == 0 {
            return Err(EmuError::InvalidArgument("watchdog: 0 instructions per millisecond".into()));
        }
        let deadline = Rc::new(Cell::new(u64::MAX));
        Ok(Self { clock, instructions_per_ms, s: WatchdogState::default(), deadline })
    }

    /// The expiry time, for the run loop.
    #[must_use]
    pub fn deadline(&self) -> Rc<Cell<u64>> {
        Rc::clone(&self.deadline)
    }

    /// The registers and times.
    #[must_use]
    pub fn state(&self) -> WatchdogState {
        self.s
    }

    /// Puts a saved state back.
    pub fn set_state(&mut self, s: WatchdogState) {
        self.s = s;
        self.schedule();
    }

    /// The period in counts; 0 is off.
    #[must_use]
    pub fn period(&self) -> u32 {
        u32::from(self.s.regs[PERIOD_HIGH]) << 16 | u32::from(self.s.regs[PERIOD_LOW])
    }

    /// Whether the period has passed since the last restart.
    #[must_use]
    pub fn expired(&self) -> bool {
        self.clock.get() >= self.deadline.get()
    }

    /// The report of an expiry, `None` before it.
    #[must_use]
    pub fn report(&self) -> Option<String> {
        if !self.expired() {
            return None;
        }
        let (period, s) = (self.period(), self.s);
        Some(format!(
            "watchdog expired: not restarted within {} ms (period {period} counts at 12 MHz); armed at instruction {}, \
             last restart at instruction {} ({} feeds), expired at instruction {}",
            u64::from(period) / COUNTS_PER_MS,
            s.armed,
            s.restarted,
            s.feeds,
            self.deadline.get(),
        ))
    }

    fn schedule(&mut self) {
        let period = u128::from(self.period());
        let deadline = if period == 0 {
            u64::MAX
        } else {
            let insns = (period * u128::from(self.instructions_per_ms)).div_ceil(u128::from(COUNTS_PER_MS));
            self.s.restarted.saturating_add(u64::try_from(insns).unwrap_or(u64::MAX))
        };
        self.deadline.set(deadline);
    }

    fn set_register(&mut self, index: usize, value: u16) {
        // A real reset cannot be taken back, so nothing changes after expiry.
        if self.expired() {
            return;
        }
        let was_off = self.period() == 0;
        if index == CLEAR {
            if value & 1 != 0 && !was_off {
                self.s.restarted = self.clock.get();
                self.s.feeds += 1;
                self.schedule();
            }
            return;
        }
        if let Some(reg) = self.s.regs.get_mut(index) {
            *reg = value;
        }
        if matches!(index, PERIOD_LOW | PERIOD_HIGH) {
            self.s.restarted = self.clock.get();
            if was_off && self.period() != 0 {
                (self.s.armed, self.s.feeds) = (self.s.restarted, 0);
            }
            self.schedule();
        }
    }

    fn register(&self, index: usize) -> u16 {
        self.s.regs.get(index).copied().unwrap_or(0)
    }

    fn check(addr: u32, size: u32) -> EmuResult<u32> {
        let offset = addr.wrapping_sub(WATCHDOG_BASE);
        if !matches!(size, 1 | 2 | 4) || offset.checked_add(size).is_none_or(|end| end > WATCHDOG_SPAN) {
            return Err(EmuError::InvalidArgument(format!("watchdog: access of {size} bytes at {addr:#x}")));
        }
        Ok(offset)
    }

    /// Loads `size` bytes at absolute address `addr`; the upper half of each 4-byte slot reads 0.
    ///
    /// # Errors
    /// `InvalidArgument` outside the block.
    pub fn load(&self, addr: u32, size: u32) -> EmuResult<u32> {
        let offset = Self::check(addr, size)?;
        let mut value = 0;
        for i in 0..size {
            let at = offset + i;
            if at & 2 == 0 {
                value |= (u32::from(self.register((at / 4) as usize)) >> (8 * (at & 1)) & 0xFF) << (8 * i);
            }
        }
        Ok(value)
    }

    /// Stores `size` bytes at absolute address `addr`.
    ///
    /// # Errors
    /// `InvalidArgument` outside the block.
    pub fn store(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let offset = Self::check(addr, size)?;
        for index in 0..(WATCHDOG_SPAN / 4) {
            let mut new = u32::from(self.register(index as usize));
            let mut touched = false;
            for i in 0..size {
                let at = offset + i;
                if at & !1 == index * 4 {
                    let shift = 8 * (at & 1);
                    new = new & !(0xFF << shift) | (value >> (8 * i) & 0xFF) << shift;
                    touched = true;
                }
            }
            if touched {
                self.set_register(index as usize, new as u16);
            }
        }
        Ok(())
    }
}

/// The watchdog as a port of the register file.
pub struct WatchdogPort(pub Rc<RefCell<WatchdogBlock>>);

impl MmioPort for WatchdogPort {
    fn owns(&self, addr: u32) -> bool {
        addr.wrapping_sub(WATCHDOG_BASE) < WATCHDOG_SPAN
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        self.0.borrow().load(addr, size)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        self.0.borrow_mut().store(addr, size, value)
    }
}
