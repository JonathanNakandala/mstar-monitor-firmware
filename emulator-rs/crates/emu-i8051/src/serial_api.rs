//! The core's side of the serial model: switching it on, the byte queues, the capture, snapshot and restore, and the
//! serial interrupts.

use crate::cpu::Cpu8051;
use crate::regs::IE;
use crate::serial::{Port, RxByte, Serial, SerialConfig, SerialState, TxRecord, UartPeer};

/// Vector of UART 0.
pub const UART0_VECTOR: u16 = 0x23;
/// Vector of UART 1 (the C517 serial channel 1 vector; the monitor PM's `LJMP` is at 0x83).
pub const UART1_VECTOR: u16 = 0x83;
const IEN2: u8 = 0x9A;
const S1CON: u8 = 0x9B;
const SCON: u8 = 0x98;

impl Cpu8051 {
    /// Switches the serial model on. Until then `SCON`, `SBUF`, `S1CON`, `S1BUF` are plain latches and the serial
    /// interrupts never fire.
    pub fn enable_serial(&mut self, config: SerialConfig) {
        self.serial = Some(Box::new(Serial::new(config)));
    }

    /// The serial parameters, if the model is on.
    #[must_use]
    pub fn serial_config(&self) -> Option<SerialConfig> {
        self.serial.as_ref().map(|s| s.state.config)
    }

    /// Queues bytes to be received by `port` as soon as the line allows (not before the current instruction).
    pub fn serial_push_rx(&mut self, port: Port, bytes: &[u8]) {
        let at = self.icount;
        self.serial_push_rx_at(port, bytes, at);
    }

    /// Queues bytes whose first frame may start at instruction count `at` or later.
    pub fn serial_push_rx_at(&mut self, port: Port, bytes: &[u8], at: u64) {
        if let Some(s) = self.serial.as_mut() {
            s.chan(port).rx.extend(bytes.iter().map(|&byte| RxByte { byte, ninth: false, not_before: at }));
        }
    }

    /// Queues one received frame with its ninth bit (`RB8` in the 9-bit modes).
    pub fn serial_push_rx_frame(&mut self, port: Port, frame: RxByte) {
        if let Some(s) = self.serial.as_mut() {
            s.chan(port).rx.push_back(frame);
        }
    }

    /// Bytes `port` transmitted and nobody took yet, oldest first.
    #[must_use]
    pub fn serial_tx(&self, port: Port) -> &[TxRecord] {
        self.serial.as_ref().map_or(&[], |s| &s.state.channels[port as usize].tx)
    }

    /// As [`Cpu8051::serial_tx`], emptying the capture.
    pub fn serial_take_tx(&mut self, port: Port) -> Vec<TxRecord> {
        self.serial.as_mut().map(|s| std::mem::take(&mut s.chan(port).tx)).unwrap_or_default()
    }

    /// Connects a peer that answers transmitted bytes (replaces any earlier one).
    pub fn serial_set_peer(&mut self, peer: Box<dyn UartPeer>) {
        if let Some(s) = self.serial.as_mut() {
            s.peer = Some(peer);
        }
    }

    /// The serial state for a snapshot; `None` when the model is off, so a core that never enabled it snapshots as
    /// before. The peer is not part of it.
    #[must_use]
    pub fn serial_state(&self) -> Option<SerialState> {
        self.serial.as_ref().map(|s| s.state.clone())
    }

    /// Restores a state taken by [`Cpu8051::serial_state`] (turns the model on if it was off; the peer is kept).
    pub fn serial_restore(&mut self, state: SerialState) {
        if let Some(s) = self.serial.as_mut() {
            s.state = state;
        } else {
            let mut s = Serial::new(state.config);
            s.state = state;
            self.serial = Some(Box::new(s));
        }
    }

    /// Brings `TI`/`RI` up to date (also done on every `SCON`/`S1CON` access and every timer tick).
    pub(crate) fn serial_poll(&mut self) {
        let now = self.icount;
        if let Some(s) = self.serial.as_mut() {
            s.poll(now, &mut self.sfr);
        }
    }

    /// The vector of a pending enabled serial interrupt (`IE.4` with `SCON.0/1`; `IEN2.0` with `S1CON.0/1`).
    pub(crate) fn serial_vector(&self) -> Option<u16> {
        let s = self.serial.as_ref()?;
        if self.s(IE) & 0x10 != 0 && self.s(SCON) & 3 != 0 {
            return Some(UART0_VECTOR);
        }
        (s.state.config.uart1 && self.s(IEN2) & 1 != 0 && self.s(S1CON) & 3 != 0).then_some(UART1_VECTOR)
    }
}
