//! The serial model: UART 0 (`SCON` 0x98, `SBUF` 0x99) and, as on the C517-style 8051 of the monitor PM and the old
//! `MStar` scaler, UART 1 (`S1CON` 0x9B, `S1BUF` 0x9C). Opt-in: the core has no serial model until
//! [`Cpu8051::enable_serial`](crate::Cpu8051::enable_serial) is called, and then only these registers change behaviour.
//!
//! Time is the core's instruction count. One instruction is `clocks_per_instruction` oscillator clocks (default 12,
//! the classic 8051 machine cycle [U for the monitor chips]); baud rates are exact in oscillator clocks and are
//! converted with that ratio, so a wrong crystal guess only scales time. Everything is lazy: flags are brought up to
//! date when `SCON`/`S1CON` is read and every 16 instructions (the timer tick), so the model never needs a clock of
//! its own and a run is bit-for-bit repeatable.

use std::collections::VecDeque;

/// Which UART.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Port {
    /// `SCON`/`SBUF`, vector 0x23, enabled by `IE.4`.
    Uart0,
    /// `S1CON`/`S1BUF`, vector 0x83, enabled by `IEN2.0`.
    Uart1,
}

/// Model parameters.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct SerialConfig {
    /// Oscillator in Hz; used only to turn instruction counts into nanoseconds.
    pub osc_hz: u32,
    /// Oscillator clocks per executed instruction.
    pub clocks_per_instruction: u32,
    /// Model the second UART (`S1CON`, `S1BUF`) too.
    pub uart1: bool,
    /// Hardware-like receive: a `REN` 0->1 write discards everything still queued for that port (bytes that arrived
    /// while the receiver was off are lost, as on silicon; the default). Off is the old lazy mode: they stay queued
    /// and are received once `REN` is set.
    pub drop_rx_on_ren: bool,
}

impl Default for SerialConfig {
    fn default() -> Self {
        Self { osc_hz: 12_000_000, clocks_per_instruction: 12, uart1: true, drop_rx_on_ren: true }
    }
}

/// One transmitted byte.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct TxRecord {
    /// Which UART sent it.
    pub port: Port,
    /// The byte.
    pub byte: u8,
    /// The ninth bit (`TB8`) as it was when the byte was written (meaningful in the 9-bit modes).
    pub ninth: bool,
    /// Instruction count at which the frame started.
    pub start: u64,
    /// Instruction count at which `TI` was raised.
    pub done: u64,
}

impl TxRecord {
    /// The start time in nanoseconds for `cfg`.
    #[must_use]
    pub fn start_ns(&self, cfg: &SerialConfig) -> u64 {
        let clocks = u128::from(self.start) * u128::from(cfg.clocks_per_instruction);
        (clocks * 1_000_000_000 / u128::from(cfg.osc_hz.max(1))) as u64
    }
}

/// The far end of a UART: told about every transmitted byte, it answers with bytes to receive (a front-end chip, a
/// host). Deterministic by contract: the answer may depend only on what it was told.
pub trait UartPeer {
    /// A byte left `rec.port`; returns the bytes the UART receives in answer (queued after the frame).
    fn on_tx(&mut self, rec: &TxRecord) -> Vec<u8>;
}

/// A byte waiting to be received.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RxByte {
    /// The byte.
    pub byte: u8,
    /// The ninth bit (sets `RB8` in the 9-bit modes; the stop bit in mode 1).
    pub ninth: bool,
    /// Earliest instruction count at which its frame may start.
    pub not_before: u64,
}

/// State of one UART (everything but the registers, which live in the core's SFR file).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Channel {
    /// Receive queue.
    pub rx: VecDeque<RxByte>,
    /// The receive buffer `SBUF` read returns.
    pub rx_reg: u8,
    /// Instruction count at which the line is free for the next transmit frame.
    pub tx_free: u64,
    /// `TI` is to be raised at this count.
    pub ti_at: Option<u64>,
    /// Instruction count at which the last received frame ended.
    pub rx_last: u64,
    /// Instruction count at which `REN` last went from 0 to 1.
    pub ren_since: u64,
    /// Everything transmitted and not yet taken.
    pub tx: Vec<TxRecord>,
}

/// The whole serial state, as saved and restored.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SerialState {
    /// The parameters.
    pub config: SerialConfig,
    /// UART 0 then UART 1.
    pub channels: [Channel; 2],
}

pub(crate) struct Serial {
    pub(crate) state: SerialState,
    pub(crate) peer: Option<Box<dyn UartPeer>>,
}

impl Serial {
    pub(crate) fn new(config: SerialConfig) -> Self {
        Self { state: SerialState { config, channels: [Channel::default(), Channel::default()] }, peer: None }
    }

    pub(crate) fn chan(&mut self, port: Port) -> &mut Channel {
        &mut self.state.channels[port as usize]
    }
}
