//! Opt-in model of the SPI flash as the running firmware writes it (`docs/spi_flash_model.md`). Attaching it changes
//! what the flash registers answer; without it nothing changes. Erases and programs go to a copy in memory and from there
//! to the machine's in-memory flash, never to a file. The board's withheld spans (Secure R2) are opaque.

mod port;

use crate::machine::Machine;
use crate::observe::{WATCH_WRITE, WatchAction};
use crate::stack::StackConfig;
use emu_core::{Addr, EmuResult, Width};
use emu_devices::spi_nor::{FlashEvent, FlashOp, SpiNor};
use port::{Bus, FSP_START, PIN, Port};
use std::cell::RefCell;
use std::rc::Rc;

/// A log line with who made it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FlashCall {
    /// The operation.
    pub event: FlashEvent,
    /// pc of the block that started it.
    pub pc: u32,
    /// Return addresses of the calls open at that moment, outermost first.
    pub callers: Vec<u32>,
}

/// The handle of an attached flash model.
#[derive(Clone)]
pub struct FlashModel(Rc<RefCell<Bus>>);

impl FlashModel {
    /// Every erase, program and status write so far.
    #[must_use]
    pub fn log(&self) -> Vec<FlashEvent> {
        self.0.borrow().chip.log.clone()
    }

    /// The status register.
    #[must_use]
    pub fn status(&self) -> u8 {
        self.0.borrow().chip.status()
    }

    /// Command-engine starts seen (reads included): zero means the firmware never used the modelled registers.
    #[must_use]
    pub fn transactions(&self) -> u64 {
        self.0.borrow().transactions
    }

    /// Cuts the power after `cells` more erased or programmed bytes ([`SpiNor::cut_power_after`]). The firmware keeps
    /// running in the emulator; take the flash image and drop the machine.
    pub fn cut_power_after(&self, cells: u64) {
        self.0.borrow_mut().chip.cut_power_after(cells);
    }

    /// Whether a cut has happened.
    #[must_use]
    pub fn power_lost(&self) -> bool {
        self.0.borrow().chip.power_lost()
    }

    /// Address of a page program whose data never arrived.
    #[must_use]
    pub fn pending(&self) -> Option<u32> {
        self.0.borrow().pending
    }
}

impl Machine {
    /// Attaches the flash model; take it off with [`Machine::remove_caller_ports`].
    ///
    /// # Errors
    /// A board whose withheld spans cannot be placed in the image.
    pub fn attach_spi_nor(&mut self) -> EmuResult<FlashModel> {
        let flash = self.map.shared_flash();
        let image = flash.image();
        let opaque = self.board().withheld_ranges(&image)?;
        let chip = SpiNor::new(&image, opaque);
        // Refused while the firmware has never written it: the pin byte then starts at 0.
        let pin = self.map.read(Addr::new(PIN), Width::Byte).map_or(0, |v| v as u8);
        let bus = Rc::new(RefCell::new(Bus::new(chip, flash, self.map.dram(), pin)));
        self.add_port(Box::new(Port(Rc::clone(&bus))));
        Ok(FlashModel(bus))
    }

    /// Calls a firmware function and returns its flash erases and writes, each with its caller chain. Replaces a stack
    /// monitor that is already attached. Registers are left as the function left them.
    ///
    /// # Errors
    /// As [`Machine::call`].
    pub fn call_logging_flash(
        &mut self,
        model: &FlashModel,
        entry: u32,
        args: &[u32],
        limit: u64,
    ) -> EmuResult<Vec<FlashCall>> {
        let watch = self.add_watch(FSP_START, 1, WATCH_WRITE, WatchAction::Stop)?;
        let exact = self.exact_watch_stop();
        self.set_exact_watch_stop(true);
        self.start_stack_monitor(StackConfig::default());
        let mut out = Vec::new();
        let ran = self.run_logging(model, entry, args, limit, &mut out);
        let _ = self.stop_stack_monitor();
        self.set_exact_watch_stop(exact);
        self.remove_watch(watch);
        ran.map(|()| out)
    }

    fn run_logging(
        &mut self,
        model: &FlashModel,
        entry: u32,
        args: &[u32],
        limit: u64,
        out: &mut Vec<FlashCall>,
    ) -> EmuResult<()> {
        let mut seen = model.log().len();
        let mut origin = (0, Vec::new());
        // A page program is logged later, when its data arrives: it keeps the origin of its command.
        let mut held = None;
        let mut pc = self.call(entry, args, &[], limit)?;
        loop {
            // The transaction that stopped the run has already happened, so its origin is read first.
            if pc != Self::CALL_RETURN {
                let frames = self.stack_monitor().map(|m| m.live_frames().map(|f| f.ret).collect::<Vec<_>>());
                let callers = frames.unwrap_or_default().into_iter().filter(|&r| r != 0 && r != Self::CALL_RETURN);
                origin = (self.watch_stop().map_or(pc, |h| h.pc), callers.collect());
            }
            for event in model.log().into_iter().skip(seen) {
                let programmed = if event.op == FlashOp::PageProgram { held.take() } else { None };
                let (pc, callers) = programmed.unwrap_or_else(|| origin.clone());
                out.push(FlashCall { event, pc, callers });
                seen += 1;
            }
            if pc == Self::CALL_RETURN {
                return Ok(());
            }
            if model.pending().is_some() {
                held = Some(origin.clone());
            }
            pc = self.run_until(&[Self::CALL_RETURN], limit)?;
        }
    }
}
