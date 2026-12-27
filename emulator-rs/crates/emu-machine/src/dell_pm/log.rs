//! The 8051's access log, kept across its resets.

use super::DellPm;
use emu_i8051::AccessLog;

impl DellPm {
    /// Counts every `MOVX` access of the 8051 into `log`, also after the application resets it.
    pub fn set_access_log(&mut self, log: AccessLog) {
        if let Some(core) = self.core.as_mut() {
            core.set_access_log(log.clone());
        }
        self.access = Some(log);
    }
}
