//! A UART far end that only listens: the byte console of the Samsung G5 PM (UART 1 is a printf-style byte
//! console with no framed forwarder). Every transmitted byte stays in the core's capture
//! ([`Cpu8051::serial_tx`](crate::Cpu8051::serial_tx)); nothing is ever received.

use crate::serial::{TxRecord, UartPeer};

/// Swallows what the UART sends and answers nothing.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ByteSink;

impl UartPeer for ByteSink {
    fn on_tx(&mut self, _rec: &TxRecord) -> Vec<u8> {
        Vec::new()
    }
}
