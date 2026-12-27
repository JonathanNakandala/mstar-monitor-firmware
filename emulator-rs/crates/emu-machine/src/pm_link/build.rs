//! Building the PM core of a board with a `pm_peer` group: the masked bank-0 image, the stand-in for bank 1, the XDATA
//! bus with the mailbox window, the serial model and the front-end peer on UART 1.

use super::window::{BASE, LEN, PmWindow, Shared};
use crate::board::pm_peer::PmPeer;
use crate::board::pm_peer_ack::stop_pc_for;
use emu_bus::{Bus, Ram};
use emu_core::{Addr, EmuError, EmuResult};
use emu_devices::front_end::{Answer, FrontEnd};
use emu_i8051::{Cpu8051, Port, SerialConfig, TxRecord, UartPeer};
use std::cell::RefCell;
use std::rc::Rc;

/// The front end on the PM's UART 1 (nothing is listening on UART 0).
struct Uart1Peer(Rc<RefCell<FrontEnd>>);

impl UartPeer for Uart1Peer {
    fn on_tx(&mut self, rec: &TxRecord) -> Vec<u8> {
        if rec.port == Port::Uart1 { self.0.borrow_mut().on_byte(rec.byte) } else { Vec::new() }
    }
}

/// Bank 0 of the PM as the profile describes it: `length` bytes from `flash_offset`, every masked range replaced by
/// `fill` WITHOUT being read (only the bytes outside the ranges are copied), padded to 64 KiB with `fill`. Nothing
/// outside `[flash_offset, flash_offset + length)` is touched, so bank 1 and anything after bank 0 stay unread.
///
/// # Errors
/// `InvalidImage` if the image does not hold the bank.
pub(crate) fn masked_bank0(image: &[u8], p: &PmPeer) -> EmuResult<Vec<u8>> {
    let (start, len) = (p.flash_offset.value as usize, p.length.value as usize);
    let short = || EmuError::InvalidImage(format!("pm_peer: the image has no PM bank 0 at {start:#x}+{len:#x}"));
    start.checked_add(len).filter(|e| *e <= image.len()).ok_or_else(short)?;
    let mut ranges: Vec<(usize, usize)> =
        p.masked.iter().map(|m| (m.offset as usize, (m.offset as usize).saturating_add(m.length as usize))).collect();
    ranges.sort_unstable();
    let mut out = vec![p.fill.value; 0x1_0000];
    let mut at = 0usize;
    for (from, to) in ranges.into_iter().chain(std::iter::once((len, len))) {
        let (from, to) = (from.min(len), to.min(len));
        if from > at {
            let src = image.get(start + at..start + from).ok_or_else(short)?;
            out.get_mut(at..from).ok_or_else(short)?.copy_from_slice(src);
        }
        at = at.max(to);
    }
    Ok(out)
}

/// The XDATA bus of the PM core: plain RAM with the window in the middle.
fn xdata(shared: &Rc<Shared>) -> EmuResult<Bus> {
    let mut bus = Bus::new();
    let top = u32::from(BASE) + LEN as u32;
    bus.add_mapped(Box::new(Ram::new(u32::from(BASE), 0)), Addr::new(0))?;
    bus.add_mapped(Box::new(PmWindow(Rc::clone(shared))), Addr::new(u32::from(BASE)))?;
    bus.add_mapped(Box::new(Ram::new(0x1_0000 - top, 0)), Addr::new(top))?;
    Ok(bus)
}

/// The PM core with its peer, booted to the main-loop top of the profile.
///
/// # Errors
/// `InvalidImage` for a missing bank, `Stuck` if the boot window does not reach `boot.stop_pc`, or the core's error.
pub(crate) fn pm_core(image: &[u8], p: &PmPeer, shared: &Rc<Shared>) -> EmuResult<(Cpu8051, Rc<RefCell<FrontEnd>>)> {
    let bank0 = masked_bank0(image, p)?;
    let stop_pc = stop_pc_for(bank0.get(..p.length.value as usize).unwrap_or_default(), p)?;
    let (from, to) = (p.bank1_stub.value.0 as usize, p.bank1_stub.value.1 as usize);
    let mut bank1 = vec![0x22u8; 0x1_0000];
    if let (Some(dst), Some(src)) = (bank1.get_mut(from..to), bank0.get(from..to)) {
        dst.copy_from_slice(src);
    }
    let mut core = Cpu8051::with_xdata(vec![bank0, bank1], xdata(shared)?);
    core.enable_serial(SerialConfig {
        osc_hz: p.osc_hz.value,
        clocks_per_instruction: p.clocks_per_instruction.value,
        ..SerialConfig::default()
    });
    let mut table: Vec<Answer> =
        p.answers.iter().map(|a| Answer { class: a.class, command: a.command, payload: a.payload.clone() }).collect();
    for a in &p.acks {
        if !table.iter().any(|t| (t.class, t.command) == (a.class, a.command)) {
            table.push(Answer { class: a.class, command: a.command, payload: Vec::new() });
        }
    }
    let front = Rc::new(RefCell::new(FrontEnd::new(table)));
    core.serial_set_peer(Box::new(Uart1Peer(Rc::clone(&front))));
    let stop = u16::try_from(stop_pc).map_err(|_| EmuError::InvalidArgument("pm_peer: boot.stop_pc".into()))?;
    if core.run_until(u64::from(p.boot_limit.value), &[stop])? != emu_i8051::RunEnd::Stopped {
        return Err(EmuError::Stuck(format!(
            "pm_peer: the PM did not reach {stop:#06x} in {} instructions (pc {:#06x})",
            p.boot_limit.value, core.pc
        )));
    }
    Ok((core, front))
}
