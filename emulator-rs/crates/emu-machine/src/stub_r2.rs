//! The stubbed Secure R2 on the machine: the ready signal and the bare completion interrupt, both source 0x31. What it
//! answers and why is in [`emu_devices::stub_r2`]. Only boards with
//! an `r2-stub` device have it.

use crate::machine::Machine;
use emu_core::EmuResult;
use emu_devices::stub_r2::{READY_BYTES, Request};

/// The interrupt source the application's Secure R2 handler is registered on.
pub const R2_IRQ: u32 = 0x31;

impl Machine {
    /// What the application asked the stubbed R2, in order (empty without the stub).
    #[must_use]
    pub fn r2_requests(&self) -> Vec<Request> {
        self.stub_r2.as_ref().map_or_else(Vec::new, emu_devices::stub_r2::StubR2::requests)
    }

    /// Whether the stubbed R2 has said it is ready.
    #[must_use]
    pub fn r2_ready(&self) -> bool {
        self.stub_r2.as_ref().is_some_and(emu_devices::stub_r2::StubR2::ready)
    }

    /// Once per tick: the ready signal after a release write, once the application has unmasked the source; then the
    /// completion of a listed request, one tick or more after its doorbell.
    pub(crate) fn stub_r2_tick(&mut self) -> EmuResult<()> {
        let Some(stub) = self.stub_r2.clone() else { return Ok(()) };
        let releases = self.release.len();
        if stub.ready_due(releases) {
            if self.irq_masked(R2_IRQ) {
                return Ok(());
            }
            for (address, byte) in READY_BYTES {
                self.write_memory(address, &[byte])?;
            }
            stub.set_ready(releases);
            self.raise_irq(R2_IRQ)?;
        } else if stub.take_completion() {
            self.raise_irq(R2_IRQ)?;
        }
        Ok(())
    }

    pub(crate) fn stub_r2_reset(&mut self) {
        if let Some(stub) = &self.stub_r2 {
            stub.reset(self.release.len());
        }
    }
}
