//! The `sequence` write mode: a register range that returns a list of values, one per read. The state (which
//! registers, which value is next) lives in a cell shared with a register-file port, so a read advances it; it is part of
//! the event snapshot trailer (marker `SEQ`), written only while a sequence is active, so a machine that never used one
//! snapshots to the same bytes as before.

use crate::board::{After, Effect, Order};
use crate::machine::Machine;
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use emu_devices::codec::{Reader, Writer};
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// Marks the optional sequence section of the trailer.
pub(super) const SEQ: u32 = 0x5145_5353; // "SSEQ"

/// One active sequence.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Active {
    values: Vec<u32>,
    width: u8,
    order: Order,
    after: After,
    pos: u32,
}

impl Active {
    /// The bytes of the current value in memory order.
    fn bytes(&self) -> Vec<u8> {
        let v = self.values.get(self.pos as usize).copied().unwrap_or(0);
        let n = usize::from(self.width);
        match self.order {
            Order::Little => v.to_le_bytes().iter().copied().take(n).collect(),
            Order::Big => v.to_be_bytes().iter().skip(4 - n).copied().collect(),
        }
    }
}

/// The active sequences by first byte address, and whether the port is in the register file.
#[derive(Debug, Default)]
pub(crate) struct SeqState {
    pub(super) items: BTreeMap<u32, Active>,
    installed: bool,
}

/// The cell the machine and the port share.
pub(crate) type SeqCell = Rc<RefCell<SeqState>>;

impl SeqState {
    pub(crate) fn is_empty(&self) -> bool {
        self.items.is_empty()
    }

    pub(crate) fn clear(&mut self) {
        self.items.clear();
    }

    /// Ends the sequences whose bytes overlap `address..address + width`.
    pub(crate) fn release(&mut self, address: u32, width: u32) {
        self.items.retain(|a, s| *a + u32::from(s.width) <= address || *a >= address + width);
    }

    fn at(&self, addr: u32) -> Option<u32> {
        self.items.range(..=addr).next_back().filter(|(a, s)| addr < **a + u32::from(s.width)).map(|(a, _)| *a)
    }

    /// The value of a read of `size` bytes at `addr`; advances the sequence when the read covers its last byte.
    fn read(&mut self, addr: u32, size: u32) -> Option<u32> {
        let start = self.at(addr)?;
        let s = self.items.get_mut(&start)?;
        let (bytes, offset) = (s.bytes(), (addr - start) as usize);
        let value =
            bytes.iter().skip(offset).take(size as usize).enumerate().fold(0, |v, (i, b)| v | u32::from(*b) << (8 * i));
        if offset + size as usize >= bytes.len() {
            if s.pos as usize + 1 < s.values.len() {
                s.pos += 1;
            } else {
                match s.after {
                    After::Hold => {}
                    After::Cycle => s.pos = 0,
                    After::Release => {
                        self.items.remove(&start);
                    }
                }
            }
        }
        Some(value)
    }

    pub(crate) fn encode(&self, w: &mut Writer) {
        w.u32(self.items.len() as u32);
        for (a, s) in &self.items {
            w.u32(*a).u8(s.width).bool(s.order == Order::Big).u8(s.after as u8).u32(s.pos).u32(s.values.len() as u32);
            s.values.iter().for_each(|v| {
                w.u32(*v);
            });
        }
    }

    pub(crate) fn decode(r: &mut Reader<'_>) -> EmuResult<Self> {
        let bad = |what: &str| EmuError::InvalidImage(format!("snapshot: events sequence {what}"));
        let mut out = Self::default();
        for _ in 0..r.u32()? {
            let (address, width) = (r.u32()?, r.u8()?);
            let order = if r.bool()? { Order::Big } else { Order::Little };
            let after = match r.u8()? {
                0 => After::Hold,
                1 => After::Cycle,
                2 => After::Release,
                _ => return Err(bad("after")),
            };
            let (pos, n) = (r.u32()?, r.u32()?);
            let values: Vec<u32> = (0..n).map(|_| r.u32()).collect::<EmuResult<_>>()?;
            if !matches!(width, 1 | 2 | 4) || pos as usize >= values.len() {
                return Err(bad("entry"));
            }
            out.items.insert(address, Active { values, width, order, after, pos });
        }
        Ok(out)
    }
}

/// The register-file port: serves the addresses of the active sequences, ignores stores to them.
struct SeqPort(SeqCell);

impl MmioPort for SeqPort {
    fn label(&self) -> &'static str {
        "event sequence"
    }

    fn owns(&self, addr: u32) -> bool {
        self.0.borrow().at(addr).is_some()
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        Ok(self.0.borrow_mut().read(addr, size).unwrap_or(0))
    }

    fn write(&mut self, _addr: u32, _size: u32, _value: u32) -> EmuResult<()> {
        Ok(())
    }
}

impl Machine {
    /// Starts (or replaces) a sequence from a `sequence` effect.
    /// `payload` (the schedule entry's) replaces the values of a width-1 sequence.
    pub(super) fn start_sequence(&mut self, effect: &Effect, payload: Option<&[u8]>) {
        let Effect::Sequence { address, values, width, order, after } = effect else { return };
        let values = match payload {
            Some(p) if *width == 1 && !p.is_empty() => p.iter().map(|b| u32::from(*b)).collect(),
            _ => values.clone(),
        };
        let s = Active { values, width: *width, order: *order, after: *after, pos: 0 };
        self.seqs.borrow_mut().release(*address, u32::from(*width));
        self.seqs.borrow_mut().items.insert(*address, s);
        self.ensure_seq_port();
    }

    /// Puts the port into the register file once, while a sequence exists.
    pub(super) fn ensure_seq_port(&mut self) {
        if !std::mem::replace(&mut self.seqs.borrow_mut().installed, true) {
            self.regs.borrow_mut().add_port(Box::new(SeqPort(Rc::clone(&self.seqs))));
        }
    }
}
