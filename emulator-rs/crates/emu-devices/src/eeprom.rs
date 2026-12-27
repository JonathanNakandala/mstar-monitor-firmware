//! A data-only model of the monitor's I2C EEPROM (M24M01-like addressing, 128 KiB; [`Part`] adds faults), a state machine fed with the master's
//! clock and data levels. Port of the reference emulator's `eeprom`; the notes there apply unchanged:
//! control bytes 0xA0/0xA2 (the second for offsets from 0x10000) [C: driver code], a 16-bit offset, 128-byte pages
//! [I: the driver splits writes there];
//! not modelled: the write-protect pin (every write is accepted [U]), the write cycle (a write is complete at the
//! stop), clock stretching and timing.

use emu_core::{EmuError, EmuResult};

mod faults;
mod snapshot;

pub use faults::{Fault, Part, Torn, Traffic};

/// Part size in bytes.
pub const SIZE: usize = 0x2_0000;
/// Write page size.
pub const PAGE: u32 = 128;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Phase {
    Idle,
    Rx,
    Ack,
    Tx,
    MasterAck,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Mode {
    Control,
    AddressHigh,
    AddressLow,
    Writing,
}

/// The slave. [`I2cEeprom::update`] is called with the master's levels whenever they change and returns the level
/// the slave drives on the data line (1 = released).
#[derive(Clone, Debug)]
pub struct I2cEeprom {
    data: Vec<u8>,
    /// `(offset, bytes)` per stop: what the master wrote.
    pub writes: Vec<(u32, Vec<u8>)>,
    /// Bytes handed out.
    pub reads: u64,
    /// Control bytes that were not 0xA0-0xAF (not acknowledged).
    pub address_errors: u32,
    phase: Phase,
    /// `None`: the control byte was refused.
    mode: Option<Mode>,
    count: u8,
    shift: u8,
    drive: u8,
    sending: bool,
    out: u8,
    master_ack: bool,
    pending: Vec<u8>,
    first: u32,
    scl: u8,
    sda: u8,
    pointer: u32,
    block: u32,
    chip: faults::Chip,
}

impl Default for I2cEeprom {
    /// An erased part (all 0xFF).
    fn default() -> Self {
        Self::blank()
    }
}

impl I2cEeprom {
    fn blank() -> Self {
        Self {
            data: vec![0xFF; SIZE],
            writes: Vec::new(),
            reads: 0,
            address_errors: 0,
            phase: Phase::Idle,
            mode: Some(Mode::Control),
            count: 0,
            shift: 0,
            drive: 1,
            sending: false,
            out: 0,
            master_ack: false,
            pending: Vec::new(),
            first: 0,
            scl: 1,
            sda: 1,
            pointer: 0,
            block: 0,
            chip: faults::Chip::default(),
        }
    }

    /// A part holding `image`.
    ///
    /// # Errors
    /// [`EmuError::InvalidImage`] unless `image` is exactly [`SIZE`] bytes.
    pub fn with_image(image: &[u8]) -> EmuResult<Self> {
        if image.len() != SIZE {
            return Err(EmuError::InvalidImage(format!("the EEPROM image must be {SIZE:#x} bytes")));
        }
        Ok(Self { data: image.to_vec(), ..Self::blank() })
    }

    /// The memory contents.
    #[must_use]
    pub fn data(&self) -> &[u8] {
        &self.data
    }

    /// Stores one byte directly, not over the bus (a master that is not modelled wire by wire).
    pub fn store(&mut self, at: usize, value: u8) {
        if let Some(b) = self.data.get_mut(at) {
            *b = value;
        }
    }

    fn reset(&mut self) {
        self.phase = Phase::Idle;
        self.mode = Some(Mode::Control);
        self.count = 0;
        self.shift = 0;
        self.drive = 1;
        self.sending = false;
        self.out = 0;
        self.master_ack = false;
        self.pending.clear();
    }

    /// The master's levels (0 or non-zero are both accepted as 0/1); returns the level the slave drives.
    pub fn update(&mut self, scl: u8, sda: u8) -> u8 {
        let (scl, sda) = (u8::from(scl != 0), u8::from(sda != 0));
        if scl != 0 && self.scl != 0 && sda != self.sda {
            if sda == 0 { self.start() } else { self.stop() }
        } else if scl != 0 && self.scl == 0 {
            self.rising(sda);
        } else if scl == 0 && self.scl != 0 {
            self.falling();
        }
        (self.scl, self.sda) = (scl, sda);
        self.drive
    }

    fn start(&mut self) {
        self.flush();
        (self.phase, self.mode, self.count, self.shift, self.drive) = (Phase::Rx, Some(Mode::Control), 0, 0, 1);
        self.sending = false;
    }

    fn stop(&mut self) {
        self.flush();
        self.reset();
    }

    fn flush(&mut self) {
        if !self.pending.is_empty() {
            self.writes.push((self.first, std::mem::take(&mut self.pending)));
            self.chip.commit(&mut self.data);
        }
    }

    fn rising(&mut self, sda: u8) {
        match self.phase {
            Phase::Rx => {
                self.shift = self.shift << 1 | sda;
                self.count += 1;
            }
            Phase::MasterAck => self.master_ack = sda == 0,
            _ => {}
        }
    }

    fn falling(&mut self) {
        match self.phase {
            Phase::Rx if self.count == 8 => {
                self.drive = u8::from(!self.byte(self.shift));
                self.phase = Phase::Ack;
            }
            Phase::Ack => {
                (self.drive, self.count, self.shift) = (1, 0, 0);
                if self.sending {
                    self.load();
                } else if self.mode.is_none() {
                    self.phase = Phase::Idle;
                } else {
                    self.phase = Phase::Rx;
                }
            }
            Phase::Tx => {
                self.count += 1;
                if self.count < 8 {
                    self.drive = self.out >> (7 - self.count) & 1;
                } else {
                    (self.drive, self.phase) = (1, Phase::MasterAck);
                }
            }
            Phase::MasterAck => {
                if self.master_ack {
                    self.load();
                } else {
                    (self.phase, self.sending, self.drive) = (Phase::Idle, false, 1);
                }
            }
            Phase::Idle | Phase::Rx => {}
        }
    }

    fn address(&self) -> usize {
        ((self.block << 16 | self.pointer) as usize) % SIZE
    }

    fn load(&mut self) {
        let stored = self.data.get(self.address()).copied().unwrap_or(0xFF);
        self.out = self.chip.send(stored);
        self.reads += 1;
        self.pointer = (self.pointer + 1) & 0xFFFF; // the 128 KB part: a block wraps by itself
        (self.count, self.phase, self.drive) = (0, Phase::Tx, self.out >> 7 & 1);
    }

    /// A received byte; returns whether it is acknowledged.
    fn byte(&mut self, value: u8) -> bool {
        let Some(value) = self.chip.receive(value, self.mode == Some(Mode::Control)) else {
            self.mode = None;
            return false;
        };
        match self.mode {
            Some(Mode::Control) => {
                if value >> 4 != 0xA {
                    self.address_errors += 1;
                    self.mode = None;
                    return false;
                }
                self.block = u32::from(value >> 1 & 1);
                if value & 1 != 0 {
                    self.sending = true;
                } else {
                    self.mode = Some(Mode::AddressHigh);
                }
            }
            Some(Mode::AddressHigh) => {
                self.pointer = u32::from(value) << 8;
                self.mode = Some(Mode::AddressLow);
            }
            Some(Mode::AddressLow) => {
                self.pointer |= u32::from(value);
                self.mode = Some(Mode::Writing);
                self.first = self.address() as u32;
            }
            Some(Mode::Writing) => {
                let at = self.address();
                if let Some(cell) = self.data.get_mut(at) {
                    self.chip.keep(at, *cell);
                    *cell = value;
                }
                if self.pending.is_empty() {
                    self.first = at as u32;
                }
                self.pending.push(value);
                let page = self.pointer & !(PAGE - 1);
                self.pointer = page | (self.pointer + 1) & (PAGE - 1);
            }
            None => {}
        }
        true
    }
}
