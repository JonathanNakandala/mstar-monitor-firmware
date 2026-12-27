//! Reading a DDC reply the way [`DdcHost`](crate::DdcHost) does, for a message that was delivered by an event instead:
//! hooks on the firmware's parser and on the routine that has put the length and checksum into the reply buffer, which
//! the map names (`DdcMap::parser`, `DdcMap::checksummed`). One implementation: `DdcHost` calls [`read_frame`] too.

use crate::ddc_map::DdcMap;
use crate::machine::Machine;
use emu_aeon_exec::{CpuMemory, HookAction};
use emu_core::{Addr, EmuResult, Width};
use std::cell::{Cell, RefCell};
use std::rc::Rc;

/// The frame in the message buffer at `buffer`: the length byte, its data and the checksum (`(len & 0x7f) + 2` bytes).
///
/// # Errors
/// A failed load of the buffer.
pub fn read_frame(mem: &mut dyn CpuMemory, buffer: u32) -> EmuResult<Vec<u8>> {
    let length = (mem.load(Addr::new(buffer), Width::Byte)? & 0x7F) as usize;
    let mut frame = vec![0u8; length + 2];
    mem.fetch(Addr::new(buffer), &mut frame)?;
    Ok(frame)
}

/// Hooks that record the parser calls and the replies of one port; removed by [`ReplyTap::remove`].
pub struct ReplyTap {
    parser: u32,
    checksummed: Option<u32>,
    parsed: Rc<Cell<usize>>,
    replies: Rc<RefCell<Vec<Vec<u8>>>>,
}

impl ReplyTap {
    /// Installs the hooks of `map` for the message buffer of `port`.
    pub fn install(machine: &mut Machine, map: &DdcMap, port: u32) -> Self {
        let (parsed, replies) = (Rc::new(Cell::new(0)), Rc::new(RefCell::new(Vec::new())));
        let buffer = map.buffers + port * map.buffer_size;
        let p = Rc::clone(&parsed);
        machine.cpu.add_hook(
            map.parser,
            Box::new(move |_, _| {
                p.set(p.get() + 1);
                Ok(HookAction::Run)
            }),
        );
        if let Some(at) = map.checksummed {
            let r = Rc::clone(&replies);
            machine.cpu.add_hook(
                at,
                Box::new(move |_, mem| {
                    r.borrow_mut().push(read_frame(mem, buffer)?);
                    Ok(HookAction::Run)
                }),
            );
        }
        Self { parser: map.parser, checksummed: map.checksummed, parsed, replies }
    }

    /// How many times the parser was entered.
    #[must_use]
    pub fn parsed(&self) -> usize {
        self.parsed.get()
    }

    /// The replies seen, oldest first (length byte, data, checksum).
    #[must_use]
    pub fn replies(&self) -> Vec<Vec<u8>> {
        self.replies.borrow().clone()
    }

    /// Takes the hooks off.
    pub fn remove(&self, machine: &mut Machine) {
        for at in [Some(self.parser), self.checksummed].into_iter().flatten() {
            machine.cpu.remove_hook(at);
        }
    }
}

/// The reply as the firmware sends it on the wire: the writes of the bytes into the transmit FIFO of the standby CPU's
/// XDATA through the bridge write routine `(xdata address, byte)`. A write at `base` starts a reply (its byte is the
/// source address 0x6E, not part of the frame); the frame is the bytes written after it into the next 127 addresses
/// (length byte, data, checksum).
pub struct TxTap {
    write: u32,
    frames: Rc<RefCell<Vec<Vec<u8>>>>,
    starts: Rc<RefCell<Vec<u64>>>,
}

impl TxTap {
    /// Hooks the bridge write routine at `write`; `base` is the XDATA address of the first transmit byte.
    pub fn install(machine: &mut Machine, write: u32, base: u32) -> Self {
        let frames: Rc<RefCell<Vec<Vec<u8>>>> = Rc::default();
        let starts: Rc<RefCell<Vec<u64>>> = Rc::default();
        let (f, t) = (Rc::clone(&frames), Rc::clone(&starts));
        machine.cpu.add_hook(
            write,
            Box::new(move |c, _| {
                let (address, byte) = (c.r[3], c.r[4] as u8);
                let mut frames = f.borrow_mut();
                if address == base {
                    t.borrow_mut().push(c.icount);
                    frames.push(Vec::new());
                } else if (base + 1..base + 0x80).contains(&address)
                    && let Some(frame) = frames.last_mut()
                {
                    frame.push(byte);
                }
                Ok(HookAction::Run)
            }),
        );
        Self { write, frames, starts }
    }

    /// The replies written so far, oldest first.
    #[must_use]
    pub fn replies(&self) -> Vec<Vec<u8>> {
        self.frames.borrow().clone()
    }

    /// The instruction count (`Cpu::icount`) at the first byte of each reply, in the order of [`TxTap::replies`].
    #[must_use]
    pub fn started_at(&self) -> Vec<u64> {
        self.starts.borrow().clone()
    }

    /// Takes the hook off.
    pub fn remove(&self, machine: &mut Machine) {
        machine.cpu.remove_hook(self.write);
    }
}
