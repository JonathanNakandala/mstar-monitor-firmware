//! The `ddc` effect: a DDC/CI message arrives on the monitor's DDC line. What the hardware does is what this
//! does, and no more: the message bytes appear in the receive FIFO (the standby CPU's XDATA, read by the firmware through
//! its bridge read routine), the port status and FIFO pointer registers read as they do after a message, a second-level
//! interrupt status bit is pending, and the first-level interrupt is raised (a nested call of the stock interrupt
//! vector, as a tick is). The firmware's own handler then fills its receive buffer and state; nothing of the server
//! routine, the gate bytes or the message buffer is touched here. The framing is `emu_devices::ddc::request`, the same
//! code [`DdcHost`](crate::DdcHost) builds its messages with.

use crate::board::{DdcRx, Effect, RegValue};
use crate::machine::Machine;
use emu_aeon_exec::HookAction;
use emu_aeon_exec::spr::SR;
use emu_core::{EmuError, EmuResult};
use emu_devices::ddc::request;
use std::collections::{BTreeMap, BTreeSet};
use std::rc::Rc;

/// The interrupt-mask SPR (bit per first-level line) and the interrupt-status SPR (pending bits).
const SPR_MASK: u16 = 0x4800;
const SPR_STATUS: u16 = 0x4802;

fn put(bytes: &mut BTreeMap<u32, u8>, r: &RegValue) {
    let le = r.value.to_le_bytes();
    bytes.extend((r.address..).zip(le.iter().copied().take(usize::from(r.width))));
}

impl Machine {
    /// The register overlay: the signal rows, the level bytes of the events, and `extra` (bytes held for one delivery).
    pub(crate) fn overlay_with(&mut self, extra: &BTreeMap<u32, u8>) {
        let mut rows = self.signal_rows.clone();
        let mut declared = BTreeSet::new();
        if let Some(rt) = &self.events {
            rows.extend(rt.level.iter().map(|(a, b)| (*a, *b)));
            declared.extend(rt.level.keys().copied());
        }
        rows.extend(extra.iter().map(|(a, b)| (*a, *b)));
        declared.extend(extra.keys().copied());
        let mut regs = self.regs.borrow_mut();
        regs.set_signal(rows);
        regs.set_declared(declared);
    }

    /// Delivers one DDC message (the profile's payload, or `payload` if given).
    ///
    /// # Errors
    /// `InvalidArgument` for a payload that does not fit the FIFO, interrupts that are not enabled, or a bridge read
    /// routine that already has a hook; any error of the interrupt's code.
    pub(crate) fn deliver_ddc(&mut self, rx: &DdcRx, payload: Option<&[u8]>) -> EmuResult<()> {
        let frame = request(payload.unwrap_or(&rx.payload))?;
        self.deliver_ddc_frame(rx, &frame)
    }

    /// The `ddc` effect of the event `name` with the bytes after the source byte given as they are (`LEN data CK`), for
    /// frames a well-behaved host would not send: a wrong checksum, a length byte that disagrees with the bytes. What the
    /// firmware's receiver makes of them is its own code. No entry is added to [`Machine::events_fired`].
    ///
    /// # Errors
    /// `InvalidArgument` for an event without a `ddc` effect; else as [`Machine::post_event`].
    pub fn post_ddc_frame(&mut self, name: &str, frame: &[u8]) -> EmuResult<()> {
        let board = Rc::clone(&self.board);
        let rx = board.events.events.get(name).and_then(|def| {
            def.effects.iter().find_map(|c| if let Effect::Ddc(rx) = &c.effect { Some(rx) } else { None })
        });
        let rx =
            rx.ok_or_else(|| EmuError::InvalidArgument(format!("board {} has no ddc event {name:?}", board.id)))?;
        self.deliver_ddc_frame(rx, frame)
    }

    fn deliver_ddc_frame(&mut self, rx: &DdcRx, frame: &[u8]) -> EmuResult<()> {
        self.interrupt_ready(rx.spr_bit)?;
        if frame.is_empty() || frame.len() as u32 + 1 >= rx.fifo_size {
            return Err(EmuError::InvalidArgument(format!(
                "ddc: a {}-byte message does not fit the {}-byte receive FIFO",
                frame.len() + 1,
                rx.fifo_size
            )));
        }
        // FIFO: the host address byte at index 0, then the frame (length byte, data, checksum); the pointer register
        // reads the index of the last byte in its low byte and of the first in its high byte (0).
        let fifo: BTreeMap<u32, u8> =
            (rx.fifo_base..).zip(std::iter::once(rx.source).chain(frame.iter().copied())).collect();
        let last = frame.len() as u32;
        let mut held = BTreeMap::new();
        put(&mut held, &RegValue { value: last, ..rx.pointer.clone() });
        for r in rx.registers.iter().chain([&rx.irq_status]) {
            put(&mut held, r);
        }
        let number = self.ddc_source(rx)?;
        let ours = self.events.as_ref().and_then(|rt| rt.fifo.as_ref()).is_some_and(|(at, _)| *at == rx.xdata_read);
        if !ours && !self.session_reads(rx.xdata_read) && self.cpu.has_hook(rx.xdata_read) {
            return Err(EmuError::InvalidArgument(format!(
                "ddc: a hook is already installed at the bridge read routine {:#x}",
                rx.xdata_read
            )));
        }
        self.runtime_mut().fifo = Some((rx.xdata_read, fifo));
        self.install_fifo_hook();
        self.overlay_with(&held);
        let result = match number {
            // The controller's status register holds the pending bit, and the source drops once it was served.
            Some(n) => self.raise_irq(n).and_then(|()| self.lower_irq(n)),
            None => self.raise_interrupt(rx.spr_bit),
        };
        self.refresh_overlay();
        result
    }

    /// With the interrupt controller on: the source number behind the profile's second-level status word, checked to
    /// be unmasked. `None` with the controller off, or for a status word that is not the controller's.
    fn ddc_source(&self, rx: &DdcRx) -> EmuResult<Option<u32>> {
        let number =
            crate::irq::number_of(rx.irq_status.address, rx.irq_status.value).filter(|_| self.irq_controller_enabled());
        match number {
            Some(n) if self.irq_masked(n) => Err(EmuError::InvalidArgument(format!(
                "ddc: the interrupt cannot be delivered now: source {n:#x} is masked in the interrupt controller"
            ))),
            n => Ok(n),
        }
    }

    /// The session's own hook answers reads of `address` from the shared XDATA bytes.
    fn session_reads(&self, address: u32) -> bool {
        self.bridge.session && self.board.hooks.pm_read == Some(address)
    }

    /// (Re)installs the bridge read hook for the receive FIFO of the event state: the firmware reads the message bytes
    /// through it, during the interrupt and later (its application task reads the first byte again).
    pub(crate) fn install_fifo_hook(&mut self) {
        let Some((at, bytes)) = self.events.as_ref().and_then(|rt| rt.fifo.clone()) else { return };
        self.bridge.xdata.borrow_mut().clone_from(&bytes);
        if self.session_reads(at) {
            return;
        }
        self.cpu.add_hook(
            at,
            Box::new(move |c, _| match bytes.get(&c.r[3]) {
                Some(b) => {
                    let back = c.r[9];
                    c.return_from(u32::from(*b));
                    Ok(HookAction::Goto(back))
                }
                None => Ok(HookAction::Run),
            }),
        );
    }

    /// Takes the receive FIFO hook off (the FIFO state itself stays in the event runtime).
    pub(crate) fn remove_fifo_hook(&mut self) {
        self.bridge.xdata.borrow_mut().clear();
        if let Some((at, _)) = self.events.as_ref().and_then(|rt| rt.fifo.as_ref())
            && !self.session_reads(*at)
        {
            self.cpu.remove_hook(*at);
        }
    }

    /// The stock vector, if first-level line `bit` can be raised now.
    fn interrupt_ready(&self, bit: u32) -> EmuResult<u32> {
        let irq = self.board.interrupt;
        let not = |why: &str| EmuError::InvalidArgument(format!("ddc: the interrupt cannot be delivered now: {why}"));
        let handler = irq.handler.ok_or_else(|| not("the board has no interrupt handler"))?;
        if self.cpu.sprs.get(SR) & irq.sr_mask == 0 {
            return Err(not("interrupts are not enabled yet (the boot has not reached the application)"));
        }
        if self.cpu.sprs.get(SPR_MASK) & (1 << bit) == 0 {
            return Err(not(&format!("line {bit} is masked in the interrupt mask")));
        }
        Ok(handler)
    }

    /// Raises first-level interrupt line `bit`: the interrupt-status SPR gets the pending bit and the stock vector runs
    /// nested on a saved copy of the registers, as the tick does (`Machine::tick`). Needs the interrupt enabled
    /// (`interrupt.sr_mask` set in SR) and the line unmasked in the interrupt-mask SPR.
    pub(crate) fn raise_interrupt(&mut self, bit: u32) -> EmuResult<()> {
        let handler = self.interrupt_ready(bit)?;
        let (irq, sr) = (self.board.interrupt, self.cpu.sprs.get(SR));
        let (saved, pending) = ((self.cpu.r, self.cpu.f, self.cpu.pc), self.cpu.sprs.get(SPR_STATUS));
        self.cpu.sprs.set(SPR_STATUS, pending | 1 << bit);
        self.cpu.sprs.set(SR, sr & !0x6);
        self.cpu.r[1] = self.cpu.r[1].wrapping_sub(0x100) & 0xFFFF_FFFC;
        self.cpu.r[9] = irq.return_address;
        self.cpu.pc = handler;
        let result = self.run_tick_handler(self.irq_budget());
        (self.cpu.r, self.cpu.f, self.cpu.pc) = saved;
        self.cpu.sprs.set(SR, sr);
        self.cpu.sprs.set(SPR_STATUS, pending);
        result
    }
}
