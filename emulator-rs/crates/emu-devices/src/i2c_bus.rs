//! The simulated I2C bus: start, repeated start, address byte, data bytes, stop, with attached [`I2cSlave`]s.
//! Used by the register-level master ([`crate::i2c_master`]) and the pin-level front end ([`crate::i2c_pins`]).
//! Offline simulation only: nothing here reaches a real bus.

use crate::codec::{Reader, Writer};
use crate::i2c_slaves::I2cSlave;
use emu_core::{EmuError, EmuResult};

/// What the bus saw, in order (for tests and for the host).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BusEvent {
    /// Start from idle.
    Start,
    /// Start while a transaction was open.
    RepeatedStart,
    /// An address byte.
    Address {
        /// The 7-bit address.
        addr: u8,
        /// True for a read.
        read: bool,
        /// Whether a slave answered.
        ack: bool,
    },
    /// A data byte sent by the master.
    Write {
        /// The byte.
        byte: u8,
        /// Whether a slave answered with an acknowledge.
        ack: bool,
    },
    /// A data byte received by the master.
    Read {
        /// The byte.
        byte: u8,
    },
    /// Stop.
    Stop,
}

/// A sequence the protocol does not allow (data without a start, a write while reading, ...).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct BusFault;

/// Where the transaction is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BusState {
    /// No transaction.
    Idle,
    /// Start seen, the address byte comes next.
    AwaitAddress,
    /// Addressed for a write; `None` if nobody answered.
    Writing(Option<usize>),
    /// Addressed for a read; `None` if nobody answered.
    Reading(Option<usize>),
}

/// The bus.
#[derive(Default)]
pub struct I2cBus {
    slaves: Vec<Box<dyn I2cSlave>>,
    state: Option<BusState>,
    /// Every event since construction or the last [`I2cBus::clear_log`].
    pub log: Vec<BusEvent>,
}

impl I2cBus {
    /// An empty bus.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// Attaches a slave.
    pub fn attach(&mut self, slave: Box<dyn I2cSlave>) {
        self.slaves.push(slave);
    }

    /// The slave at index `i` (attach order).
    #[must_use]
    pub fn slave(&self, i: usize) -> Option<&dyn I2cSlave> {
        self.slaves.get(i).map(AsRef::as_ref)
    }

    /// The slave at index `i`, mutably.
    pub fn slave_mut(&mut self, i: usize) -> Option<&mut (dyn I2cSlave + 'static)> {
        self.slaves.get_mut(i).map(AsMut::as_mut)
    }

    /// Forgets the event log.
    pub fn clear_log(&mut self) {
        self.log.clear();
    }

    /// The transaction state.
    #[must_use]
    pub fn state(&self) -> BusState {
        self.state.unwrap_or(BusState::Idle)
    }

    /// Start or repeated start.
    pub fn start(&mut self) {
        let repeated = self.state() != BusState::Idle;
        self.log.push(if repeated { BusEvent::RepeatedStart } else { BusEvent::Start });
        self.state = Some(BusState::AwaitAddress);
    }

    /// Sends a byte: the address byte after a start, a data byte after that. Returns the ACK.
    ///
    /// # Errors
    /// [`BusFault`] with no start, or a data write in a read transaction.
    pub fn write(&mut self, byte: u8) -> Result<bool, BusFault> {
        match self.state() {
            BusState::AwaitAddress => {
                let (addr, read) = (byte >> 1, byte & 1 != 0);
                let found = self.slaves.iter().position(|s| s.address() == addr);
                let found = found.filter(|i| self.slaves.get_mut(*i).is_some_and(|s| s.ready()));
                if let Some(slave) = found.and_then(|i| self.slaves.get_mut(i)) {
                    slave.start(read);
                }
                self.state = Some(if read { BusState::Reading(found) } else { BusState::Writing(found) });
                self.log.push(BusEvent::Address { addr, read, ack: found.is_some() });
                Ok(found.is_some())
            }
            BusState::Writing(found) => {
                let ack = found.and_then(|i| self.slaves.get_mut(i)).is_some_and(|s| s.write(byte));
                self.log.push(BusEvent::Write { byte, ack });
                Ok(ack)
            }
            BusState::Idle | BusState::Reading(_) => Err(BusFault),
        }
    }

    /// Receives a byte (0xFF if nobody is addressed: the line floats high).
    ///
    /// # Errors
    /// [`BusFault`] unless a read transaction is open.
    pub fn read(&mut self) -> Result<u8, BusFault> {
        let BusState::Reading(found) = self.state() else { return Err(BusFault) };
        let byte = found.and_then(|i| self.slaves.get_mut(i)).map_or(0xFF, |s| s.read());
        self.log.push(BusEvent::Read { byte });
        Ok(byte)
    }

    /// Stop. Harmless when idle.
    pub fn stop(&mut self) {
        if let Some(BusState::Writing(Some(i)) | BusState::Reading(Some(i))) = self.state
            && let Some(slave) = self.slaves.get_mut(i)
        {
            slave.stop();
        }
        if self.state() != BusState::Idle {
            self.log.push(BusEvent::Stop);
        }
        self.state = None;
    }

    /// Slave state, in attach order, as bytes.
    #[must_use]
    pub fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.u32(self.slaves.len() as u32);
        self.slaves.iter().for_each(|s| {
            w.bytes(&s.save());
        });
        w.finish()
    }

    /// Puts back [`I2cBus::snapshot`] onto the same slaves.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] if the slave count or a slave's state does not fit.
    pub fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let mut r = Reader::new(data);
        if r.u32()? as usize != self.slaves.len() {
            return Err(EmuError::InvalidImage("i2c bus snapshot: slave count".into()));
        }
        for s in &mut self.slaves {
            if !s.load(r.bytes()?) {
                return Err(EmuError::InvalidImage("i2c bus snapshot: slave state".into()));
            }
        }
        r.done()?;
        self.state = None;
        Ok(())
    }
}
