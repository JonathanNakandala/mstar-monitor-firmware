//! DDC/CI framing and register-handle arithmetic from the reference emulator's `ddc`.
//!
//! The Python `DdcHost` mostly drives the CPU (hooks on the parser, the reply builder and the register read, running
//! the main loop for two passes). That part needs the executor and stays in the machine layer; this module is the
//! pure part: how a request is laid out in the firmware's message buffer, how a reply is read back, and how a firmware
//! register handle maps to a CPU address and bank [C: `ddc.py`].

use emu_core::{EmuError, EmuResult};

/// CPU address of the register space (RIU).
pub const BASE: u32 = 0xA000_0000;
/// DDC/CI host address byte (source of requests).
pub const HOST: u8 = 0x51;
/// DDC/CI display address byte.
pub const DISPLAY: u8 = 0x6E;
/// Message buffers: base, size per port [C].
pub const BUFFERS: u32 = 0x48_78E2;
/// Size of one port's message buffer.
pub const BUFFER_SIZE: u32 = 0x40;
/// Bytes received, per port.
pub const LENGTHS: u32 = 0x46_A326;
/// Receiver state, per port.
pub const STATES: u32 = 0x46_A334;
/// State value meaning "message complete".
pub const COMPLETE: u8 = 5;
/// Timer/watchdog register bank (0xA0006000).
pub const WATCHDOG_BANK: u32 = 0x30;
/// Longest payload a message header can describe (7 length bits).
pub const MAX_PAYLOAD: usize = 0x7F;

/// RIU bank number of a CPU register address.
#[must_use]
pub fn bank_of(address: u32) -> u32 {
    address.wrapping_sub(BASE) >> 9
}

/// CPU address behind a firmware register handle; `None` for bank 0, which the firmware skips.
#[must_use]
pub fn register_address(handle: u32) -> Option<u32> {
    if handle & 0x7F_FF00 == 0 {
        return None;
    }
    Some(BASE.wrapping_add((handle & 0x7F_FFFF).wrapping_mul(2)).wrapping_sub(handle & 1))
}

/// The message as the receiver stores it: `0x80 | length`, payload, checksum (`0x6E ^ 0x51` xor everything before).
///
/// # Errors
/// [`EmuError::InvalidArgument`] if the payload is longer than [`MAX_PAYLOAD`].
pub fn request(payload: &[u8]) -> EmuResult<Vec<u8>> {
    if payload.len() > MAX_PAYLOAD {
        return Err(EmuError::InvalidArgument(format!("DDC payload of {} bytes", payload.len())));
    }
    let mut body = vec![0x80 | payload.len() as u8];
    body.extend_from_slice(payload);
    let check = body.iter().fold(DISPLAY ^ HOST, |c, b| c ^ b);
    body.push(check);
    Ok(body)
}

/// A reply as read from the message buffer: the length byte, the data, the checksum (the 0x6E source byte is not in it).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Reply {
    /// The data between the length byte and the checksum.
    pub data: Vec<u8>,
    /// The checksum byte, if the buffer held one.
    pub checksum: Option<u8>,
}

impl Reply {
    /// Reads `0x80 | n` followed by `n` data bytes and (optionally) a checksum. Some recorded replies (the version
    /// string) carry no checksum byte [C: `emulator_validation/results/*.json`].
    ///
    /// # Errors
    /// [`EmuError::InvalidArgument`] if the length byte is missing or promises more data than there is.
    pub fn parse(raw: &[u8]) -> EmuResult<Self> {
        let bad = || EmuError::InvalidArgument("malformed DDC reply".into());
        let (&head, rest) = raw.split_first().ok_or_else(bad)?;
        let n = usize::from(head & 0x7F);
        let data = rest.get(..n).ok_or_else(bad)?.to_vec();
        Ok(Self { data, checksum: rest.get(n).copied() })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn handles_and_banks() {
        assert_eq!(register_address(0xFF), None);
        assert_eq!(register_address(0x42E), Some(BASE + 0x42E * 2));
        assert_eq!(register_address(0x2E80_0048), None);
        assert_eq!(register_address(0x10_2F01), Some(BASE + 0x10_2F01 * 2 - 1));
        assert_eq!(bank_of(0xA000_6000), WATCHDOG_BANK);
        assert_eq!(bank_of(BASE), 0);
    }

    #[test]
    fn request_framing_and_reply_parsing() {
        let r = request(&[0x01, 0x10]).unwrap();
        assert_eq!(r, vec![0x82, 0x01, 0x10, 0x3F ^ 0x82 ^ 0x01 ^ 0x10]);
        assert!(request(&[0; 0x80]).is_err());
        let p = Reply::parse(&[0x80, 0xBE]).unwrap();
        assert_eq!((p.data.len(), p.checksum), (0, Some(0xBE)));
        assert!(Reply::parse(&[0x86, 1, 2]).is_err());
        assert!(Reply::parse(&[]).is_err());
    }
}
