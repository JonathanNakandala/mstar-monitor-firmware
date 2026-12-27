//! The send box's message on the real machine: the emulator's own `DdcHost`, on the boards that have a main-loop map.

use crate::sim::EmuSim;
use emu_machine::{BOOT_LIMIT, DdcHost, DdcMap};

impl EmuSim {
    /// Sends `payload` to port 0 and says what came back.
    pub(crate) fn send_ddc(&mut self, payload: &[u8]) -> Result<String, String> {
        let text = |e: &dyn std::fmt::Display| e.to_string();
        let map = DdcMap::for_run(self.machine.board())?;
        let top = self.machine.main_loop().map_err(|e| text(&e))?;
        if self.machine.cpu.pc != top {
            self.machine.run_until(&[top], BOOT_LIMIT).map_err(|e| text(&e))?;
        }
        let reply = DdcHost::with_map(&mut self.machine, &[], map).send(payload, 0, 2).map_err(|e| text(&e))?;
        let hex = reply.reply.iter().fold(String::new(), |s, b| format!("{s}{b:02x}"));
        Ok(format!("{} {hex}", reply.ended))
    }
}
