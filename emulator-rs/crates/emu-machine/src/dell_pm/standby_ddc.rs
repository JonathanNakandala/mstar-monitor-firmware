//! A DDC/CI message that reaches the 8051 in standby. The bus and the slave hardware are not modelled: the message is
//! put where the program's own receive routine leaves a complete one (port 0: record `0x5009`, byte count `0x51B7`,
//! state `0x51CD` = 5 [C]); its standby loop then handles it and writes its answer into the same record. Which socket
//! port 0 serves is unknown. The `DisplayPort` AUX slave blocks (`0x11xx`, `0x12xx`) and their interrupt are left out.

use super::DellSystem;

const RECORD: u16 = 0x5009;
const COUNT: u16 = 0x51B7;
const STATE: u16 = 0x51CD;
const COMPLETE: u8 = 5;
/// Record bytes (the port records lie this far apart).
const SIZE: u8 = 0x32;

impl DellSystem {
    /// Delivers a DDC/CI message, given from the opcode on (`[0x03, 0xD6, 0, 1]` sets power mode 1; the length byte is
    /// added). Returns false, and delivers nothing, unless the 8051 is in its standby loop, or for a message that does
    /// not fit.
    #[must_use]
    pub fn standby_ddc(&self, message: &[u8]) -> bool {
        let pm = self.pm();
        let Ok(length) = u8::try_from(message.len()) else { return false };
        if pm.get(0x5536) != 2 || length == 0 || length >= SIZE - 1 {
            return false;
        }
        for (at, byte) in (RECORD..).zip(std::iter::once(0x80 | length).chain(message.iter().copied())) {
            pm.set(at, byte);
        }
        pm.set(COUNT, 1);
        pm.set(STATE, COMPLETE);
        true
    }

    /// The answer the 8051 left for the last [`DellSystem::standby_ddc`], as the host would read it (address byte
    /// `0x6E` first). `None` while the message is still waiting.
    #[must_use]
    pub fn standby_ddc_reply(&self) -> Option<Vec<u8>> {
        let pm = self.pm();
        if pm.get(STATE) == COMPLETE {
            return None;
        }
        let length = pm.get(RECORD) & 0x7F;
        if pm.get(RECORD) & 0x80 == 0 || length >= SIZE - 1 {
            return None;
        }
        let body = (0..u16::from(length) + 2).map(|i| pm.get(RECORD + i));
        Some(std::iter::once(0x6E).chain(body).collect())
    }
}
