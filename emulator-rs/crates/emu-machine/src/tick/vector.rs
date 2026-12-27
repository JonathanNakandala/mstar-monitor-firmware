//! Vector delivery of the tick (`interrupt.delivery = "vector"`; opt-in, never the default).
//!
//! At the same event moment as the nested call the machine raises the executor's tick (`Cpu::raise_tick`): with TTMR[IE]
//! set the tick becomes pending and the executor enters vector 5 before the next instruction once SR[TEE] is set. The
//! firmware's own stub then runs through exception entry (EPCR, ESR, live SR) and `rfe`, in the main run loop.
//! Differences from the nested call: the stub's prologue and epilogue instructions count in `icount`; the tick is lost
//! while TTMR[IE] is clear (the firmware has not armed the timer); a pending tick stays pending until the firmware
//! writes TTMR (the executor re-enters at once after `rfe` otherwise); a snapshot does not carry a pending tick.

use crate::machine::Machine;
use emu_core::EmuResult;

impl Machine {
    /// The vector-mode tick event: raise the tick (nothing without a handler on the board, so the boards without a
    /// known ISR keep running tick-free), schedule the next event and do the housekeeping the nested call did.
    pub(crate) fn tick_vector(&mut self) -> EmuResult<()> {
        let irq = self.board.interrupt;
        if irq.handler.is_some() {
            self.cpu.raise_tick();
            if self.cpu.tick_pending() {
                self.shared.interrupts.set(self.shared.interrupts.get() + 1);
            }
        }
        self.cpu.next_event = self.cpu.icount + self.tick_period();
        if irq.handler.is_some() {
            self.scenario_tick();
            self.events_tick()?;
            self.stub_r2_tick()?;
            self.deliver_irqs()?;
        }
        Ok(())
    }

    /// Switches the delivery mode of this machine (the opt-in override: a profile is not edited).
    pub fn set_interrupt_delivery(&mut self, delivery: crate::Delivery) {
        std::rc::Rc::make_mut(&mut self.board).interrupt.delivery = delivery;
    }
}
