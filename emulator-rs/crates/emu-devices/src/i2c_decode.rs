//! The pin decoder of the simulated bus: follows the clock and data levels a bit-banging master produces and drives the
//! [`I2cBus`] behind them. Start/stop are SDA edges while SCL is high, bits are sampled on SCL rising, the slave's ACK
//! and data bits are driven after SCL falling. Shared by [`crate::i2c_pins::GpioBus`] (the `0xA0000840` window) and the
//! HDMI DDC EEPROM pads ([`crate::hdmi_edid`]); offline simulation only.

use crate::i2c_bus::{BusState, I2cBus};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Phase {
    /// Waiting for a start (or after a refused address).
    Idle,
    /// Receiving a byte from the master: bits so far, shift register.
    Rx(u8, u8),
    /// The slave drives the ACK bit for the byte just received.
    AckOut(bool),
    /// The slave sends a byte: next bit index, byte.
    Tx(u8, u8),
    /// The master's ACK bit after a sent byte.
    AckIn(bool),
}

/// The decoder with the bus behind it.
pub struct PinDecoder {
    bus: I2cBus,
    phase: Phase,
    scl: u8,
    sda: u8,
    drive: u8,
}

impl PinDecoder {
    /// A decoder with `bus` behind the pins; both lines start released (high).
    #[must_use]
    pub fn new(bus: I2cBus) -> Self {
        Self { bus, phase: Phase::Idle, scl: 1, sda: 1, drive: 1 }
    }

    /// The bus (event log, slaves).
    #[must_use]
    pub fn bus(&self) -> &I2cBus {
        &self.bus
    }

    /// The bus, mutably.
    pub fn bus_mut(&mut self) -> &mut I2cBus {
        &mut self.bus
    }

    /// The level the slave side drives on SDA (1 = released, 0 = pulled low).
    #[must_use]
    pub fn drive(&self) -> u8 {
        self.drive
    }

    /// Forgets a transaction in progress and releases the line (the device was disconnected from the pins).
    pub fn disconnect(&mut self) {
        self.bus.stop();
        self.phase = Phase::Idle;
        self.drive = 1;
    }

    fn next_tx(&mut self) -> Phase {
        match self.bus.read() {
            Ok(b) => Phase::Tx(1, b),
            Err(_) => Phase::Idle,
        }
    }

    /// The master's levels are now `scl` and `sda` (the master's own contribution, 1 = high or released).
    pub fn update(&mut self, scl: u8, sda: u8) {
        let (ps, pd) = (self.scl, self.sda);
        (self.scl, self.sda) = (scl, sda);
        if scl == 1 && ps == 1 && pd != sda {
            if sda == 0 {
                self.bus.start();
                self.phase = Phase::Rx(0, 0);
            } else {
                self.bus.stop();
                self.phase = Phase::Idle;
            }
            self.drive = 1;
        } else if scl == 1 && ps == 0 {
            match self.phase {
                Phase::Rx(n, sh) => self.phase = Phase::Rx(n + 1, sh << 1 | sda),
                Phase::AckIn(_) => self.phase = Phase::AckIn(sda == 0),
                _ => {}
            }
        } else if scl == 0 && ps == 1 {
            self.on_fall();
        }
    }

    fn on_fall(&mut self) {
        match self.phase {
            Phase::Rx(8, byte) => {
                let ack = self.bus.write(byte).unwrap_or(false);
                self.drive = u8::from(!ack);
                self.phase = Phase::AckOut(ack);
            }
            Phase::AckOut(ack) => {
                self.drive = 1;
                self.phase = if !ack {
                    Phase::Idle
                } else if matches!(self.bus.state(), BusState::Reading(_)) {
                    let p = self.next_tx();
                    if let Phase::Tx(_, b) = p {
                        self.drive = b >> 7 & 1;
                    }
                    p
                } else {
                    Phase::Rx(0, 0)
                };
            }
            Phase::Tx(8, _) => {
                self.drive = 1;
                self.phase = Phase::AckIn(false);
            }
            Phase::Tx(n, b) => {
                self.drive = b >> (7 - n) & 1;
                self.phase = Phase::Tx(n + 1, b);
            }
            Phase::AckIn(master_ack) => {
                self.phase = if master_ack { self.next_tx() } else { Phase::Idle };
                if let Phase::Tx(_, b) = self.phase {
                    self.drive = b >> 7 & 1;
                }
            }
            Phase::Rx(..) | Phase::Idle => {}
        }
    }
}
