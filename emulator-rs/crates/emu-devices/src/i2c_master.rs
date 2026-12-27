//! A register-level I2C master in front of a simulated [`I2cBus`]. [U] The register layout is the emulator's own:
//! no AP hardware I2C master driver was found in the KTC/GP27U application (its "Master I2C state machine error"
//! strings, "EMIIC*" names, are not referenced by any code; `hwi2c.c` is a GPIO bit-bang driver), so there is no firmware layout to copy. The behaviour is what a polling
//! driver needs: a command register, a data register, a status register whose BUSY bit drops after `latency` reads.
//!
//! Registers (little-endian words, any access width): `+0x00` CTRL (write: START=1, STOP=2, WRITE=4 sends DATA,
//! READ=8 receives into DATA, NACK=0x10 sends NACK for that read, RESET=0x80), `+0x04` DATA, `+0x08` STATUS (BUSY=1,
//! DONE=2, NACK=4, ERR=8, TIMEOUT=0x10, ACTIVE=0x20, state in bits 8..11; write 1 to DONE/NACK/ERR/TIMEOUT clears),
//! `+0x0C` CLKDIV (latch). Not modelled: clock timing, stretching, arbitration.

use crate::codec::{Reader, Writer};
use crate::i2c_bus::{BusState, I2cBus};
use crate::{Device, Region};
use emu_core::{Addr, EmuError, EmuResult, Width};

/// Default CPU address [U]: a window with no known firmware use.
pub const BASE: u32 = 0xA0F0_0000;
/// Window size.
pub const SIZE: u32 = 0x10;
const CTRL: u32 = 0;
const DATA: u32 = 4;
const STATUS: u32 = 8;

/// CTRL bits.
pub mod ctrl {
    /// Generate a start (or repeated start).
    pub const START: u32 = 1;
    /// Generate a stop.
    pub const STOP: u32 = 2;
    /// Send DATA.
    pub const WRITE: u32 = 4;
    /// Receive a byte into DATA.
    pub const READ: u32 = 8;
    /// With READ: send NACK after the byte (the last byte).
    pub const NACK: u32 = 0x10;
    /// Clear the state machine and all sticky status bits.
    pub const RESET: u32 = 0x80;
}

/// STATUS bits.
pub mod status {
    /// A command is still running.
    pub const BUSY: u32 = 1;
    /// The last command finished.
    pub const DONE: u32 = 2;
    /// The last write byte got no acknowledge.
    pub const NACK: u32 = 4;
    /// Master state machine error (sequence not allowed, or injected).
    pub const ERR: u32 = 8;
    /// The last command timed out (injected).
    pub const TIMEOUT: u32 = 0x10;
    /// A transaction is open (start without stop).
    pub const ACTIVE: u32 = 0x20;
    /// Sticky bits a write of 1 clears.
    pub const STICKY: u32 = DONE | NACK | ERR | TIMEOUT;
}

/// The master and its bus.
pub struct I2cMaster {
    base: u32,
    bus: I2cBus,
    data: u32,
    clkdiv: u32,
    flags: u32,
    busy: u32,
    latency: u32,
    timeouts: u32,
    errors: u32,
}

impl I2cMaster {
    /// A master at `base` with `bus`; BUSY stays up for `latency` STATUS reads after each command.
    #[must_use]
    pub fn new(base: u32, bus: I2cBus, latency: u32) -> Self {
        Self { base, bus, data: 0, clkdiv: 0, flags: 0, busy: 0, latency, timeouts: 0, errors: 0 }
    }

    /// The bus.
    #[must_use]
    pub fn bus(&self) -> &I2cBus {
        &self.bus
    }

    /// The bus, mutably (attach slaves, read the event log).
    pub fn bus_mut(&mut self) -> &mut I2cBus {
        &mut self.bus
    }

    /// The next `n` commands time out: nothing reaches the bus, TIMEOUT is set, DONE is not.
    pub fn inject_timeout(&mut self, n: u32) {
        self.timeouts = n;
    }

    /// The next `n` commands fail with a state machine error (ERR set, sticky until RESET or write-1-clear).
    pub fn inject_error(&mut self, n: u32) {
        self.errors = n;
    }

    fn state_nibble(&self) -> u32 {
        if self.flags & status::ERR != 0 {
            return 0xF;
        }
        match self.bus.state() {
            BusState::Idle => 0,
            BusState::AwaitAddress => 1,
            BusState::Writing(_) => 2,
            BusState::Reading(_) => 3,
        }
    }

    fn status_word(&self) -> u32 {
        let active = if self.bus.state() == BusState::Idle { 0 } else { status::ACTIVE };
        let busy = if self.busy > 0 { status::BUSY } else { 0 };
        self.flags | busy | active | self.state_nibble() << 8
    }

    fn command(&mut self, cmd: u32) {
        if cmd & ctrl::RESET != 0 {
            self.bus.stop();
            (self.flags, self.busy) = (0, 0);
            return;
        }
        self.flags &= !(status::DONE | status::NACK | status::TIMEOUT);
        if self.timeouts > 0 {
            self.timeouts -= 1;
            self.flags |= status::TIMEOUT;
            return;
        }
        if self.errors > 0 || self.flags & status::ERR != 0 {
            self.errors = self.errors.saturating_sub(1);
            self.flags |= status::ERR;
            return;
        }
        let ok = self.run(cmd);
        self.flags |= if ok { status::DONE } else { status::ERR };
        self.busy = self.latency;
    }

    fn run(&mut self, cmd: u32) -> bool {
        if cmd & ctrl::START != 0 {
            self.bus.start();
        }
        if cmd & ctrl::WRITE != 0 {
            match self.bus.write(self.data as u8) {
                Ok(true) => {}
                Ok(false) => self.flags |= status::NACK,
                Err(_) => return false,
            }
        }
        if cmd & ctrl::READ != 0 {
            match self.bus.read() {
                Ok(b) => self.data = u32::from(b),
                Err(_) => return false,
            }
        }
        if cmd & ctrl::STOP != 0 {
            self.bus.stop();
        }
        true
    }
}

impl Region for I2cMaster {
    fn size(&self) -> u32 {
        SIZE
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        let n = width.bytes() as u32;
        if offset + n > SIZE {
            return Err(EmuError::BadAccess { addr: Addr::new(self.base + offset), width });
        }
        let word = match offset & !3 {
            CTRL => 0,
            DATA => self.data,
            STATUS => {
                let w = self.status_word();
                self.busy = self.busy.saturating_sub(1);
                w
            }
            _ => self.clkdiv,
        };
        let mask = if n >= 4 { u32::MAX } else { (1 << (8 * n)) - 1 };
        Ok((word >> (8 * (offset & 3))) & mask)
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        let n = width.bytes() as u32;
        if offset + n > SIZE {
            return Err(EmuError::BadAccess { addr: Addr::new(self.base + offset), width });
        }
        let shift = 8 * (offset & 3);
        let mask = if n >= 4 { u32::MAX } else { ((1u32 << (8 * n)) - 1) << shift };
        let merge = |old: u32| (old & !mask) | ((value << shift) & mask);
        match offset & !3 {
            CTRL => self.command(value << shift),
            DATA => self.data = merge(self.data) & 0xFF,
            STATUS => self.flags &= !((value << shift) & status::STICKY),
            _ => self.clkdiv = merge(self.clkdiv),
        }
        Ok(())
    }
}

impl Device for I2cMaster {
    fn base(&self) -> Addr {
        Addr::new(self.base)
    }

    fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.u32(self.data).u32(self.clkdiv).u32(self.flags).u32(self.busy).u32(self.timeouts).u32(self.errors);
        w.bytes(&self.bus.snapshot());
        w.finish()
    }

    fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        let v = [r.u32()?, r.u32()?, r.u32()?, r.u32()?, r.u32()?, r.u32()?];
        self.bus.restore(r.bytes()?)?;
        r.done()?;
        [self.data, self.clkdiv, self.flags, self.busy, self.timeouts, self.errors] = v;
        Ok(())
    }
}
