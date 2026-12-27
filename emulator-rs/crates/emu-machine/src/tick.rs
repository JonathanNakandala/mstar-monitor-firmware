//! Tick delivery: the timer interrupt is run as a nested call of the stock handler.

mod vector;

use crate::board::Delivery;
use crate::machine::Machine;
use emu_aeon_exec::spr::SR;
use emu_core::EmuResult;

impl Machine {
    /// Delivers the timer interrupt, called at the top of a run pass once `icount >= next_event`. With SR[TEE] clear
    /// (the whole boot to the application entry) nothing runs and the next event is one period away. Otherwise the stock
    /// handler runs on a saved copy of the registers; the exception entry and exit code of the prefix is not executed.
    ///
    /// # Errors
    /// `Stuck` if the handler does not return within 100,000 instructions, or any error of the handler's code.
    pub fn tick(&mut self) -> EmuResult<()> {
        self.pm_advance();
        if self.board.interrupt.delivery == Delivery::Vector {
            return self.tick_vector();
        }
        let sr = self.cpu.sprs.get(SR);
        let irq = self.board.interrupt;
        let Some(handler) = irq.handler.filter(|_| sr & irq.sr_mask != 0) else {
            self.cpu.next_event = self.cpu.icount + self.tick_period();
            return Ok(());
        };
        let saved = (self.cpu.r, self.cpu.f, self.cpu.pc);
        self.cpu.sprs.set(SR, sr & !0x6);
        self.cpu.r[1] = self.cpu.r[1].wrapping_sub(0x100) & 0xFFFF_FFFC;
        self.cpu.r[9] = irq.return_address;
        self.cpu.pc = handler;
        self.regs.borrow_mut().set_in_tick(true);
        let ran = self.run_tick_handler(irq.budget);
        self.regs.borrow_mut().set_in_tick(false);
        ran?;
        (self.cpu.r, self.cpu.f, self.cpu.pc) = saved;
        self.cpu.sprs.set(SR, sr);
        self.cpu.next_event = self.cpu.icount + self.tick_period();
        self.shared.interrupts.set(self.shared.interrupts.get() + 1);
        self.scenario_tick();
        self.events_tick()?;
        self.stub_r2_tick()?;
        self.deliver_irqs()?;
        Ok(())
    }
}
