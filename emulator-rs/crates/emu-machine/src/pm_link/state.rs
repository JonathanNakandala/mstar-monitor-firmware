//! The PM link in a machine snapshot: a footer after everything else, present only while a link is attached, so the
//! bytes of a snapshot without one are exactly what they were before. Layout: `[state][u32 length of state][MAGIC]`.

use super::PmLink;
use super::window::{BASE, LEN};
use crate::machine::Machine;
use emu_core::{Addr, EmuError, EmuResult, Width};
use emu_devices::codec::{Reader, Writer};
use emu_devices::front_end::FrontEnd;
use emu_i8051::SerialState;

/// Footer format 2: the XDATA image is really there. Format 1 (`EMPMLINK`) stored 64 KiB of zeros, because the
/// block read of the three-region XDATA bus fails across a region edge and its error was dropped.
const MAGIC: &[u8; 8] = b"EMPMLNK2";
const XDATA: usize = 0x1_0000;

fn invalid(what: &str) -> EmuError {
    EmuError::InvalidImage(format!("snapshot: pm link {what}"))
}

/// A decoded footer, checked completely before anything is changed.
pub(crate) struct Decoded {
    activated: bool,
    origin: Option<(u64, u64)>,
    pc: u16,
    icount: u64,
    iram: Vec<u8>,
    sfr: Vec<u8>,
    in_service: bool,
    bank: usize,
    xdata: Vec<u8>,
    serial: Option<SerialState>,
    front: FrontEnd,
}

impl PmLink {
    fn encode(&self, w: &mut Writer) {
        let c = &self.core;
        w.bool(self.shared.activated.get()).bool(self.origin.is_some());
        let (a, p) = self.origin.unwrap_or_default();
        w.u64(a).u64(p).u32(u32::from(c.pc)).u64(c.icount).bytes(&c.iram).bytes(&c.sfr);
        w.bool(c.in_service).u32(c.code().active() as u32);
        w.bytes(&xdata_image(c));
        w.bool(c.serial_state().is_some());
        if let Some(s) = c.serial_state() {
            w.bytes(&serial_bytes(&s));
        }
        self.front.borrow().encode_state(w);
    }
}

/// The 64 KiB XDATA as bytes. The bus has three regions (RAM, the mailbox window, RAM) and a block read stops at a region
/// edge, so it is read one region at a time; each part is a whole region, so the read cannot fail.
fn xdata_image(c: &emu_i8051::Cpu8051) -> Vec<u8> {
    let mut image = vec![0u8; XDATA];
    let (win, top) = (usize::from(BASE), usize::from(BASE) + LEN);
    for (from, to) in [(0, win), (win, top), (top, XDATA)] {
        if let Some(part) = image.get_mut(from..to) {
            let read = c.xdata().read_block(Addr::new(from as u32), part);
            debug_assert!(read.is_ok(), "pm link: XDATA block {from:#x}..{to:#x} unreadable");
        }
    }
    image
}

fn serial_bytes(s: &SerialState) -> Vec<u8> {
    super::serial_codec::encode(s)
}

impl Machine {
    /// Appends the footer when a link is attached.
    pub(crate) fn pm_footer(&self, mut bytes: Vec<u8>) -> Vec<u8> {
        if let Some(link) = &self.pm_link {
            let mut w = Writer::new();
            link.encode(&mut w);
            let state = w.finish();
            bytes.extend_from_slice(&state);
            bytes.extend_from_slice(&(state.len() as u32).to_le_bytes());
            bytes.extend_from_slice(MAGIC);
        }
        bytes
    }

    /// Splits the footer off `data` and decodes it against the attached link; nothing changes yet.
    pub(crate) fn pm_decode<'a>(&self, data: &'a [u8]) -> EmuResult<(&'a [u8], Option<Decoded>)> {
        let footer = data.len().checked_sub(MAGIC.len()).and_then(|at| data.get(at..)) == Some(MAGIC.as_slice());
        let Some(link) = &self.pm_link else {
            return if footer {
                Err(invalid("was attached when this snapshot was made; this machine has none"))
            } else {
                Ok((data, None))
            };
        };
        if !footer {
            return Err(invalid("is attached here but the snapshot was made without one"));
        }
        let bad = || invalid("footer");
        let body = data.get(..data.len() - MAGIC.len()).ok_or_else(bad)?;
        let at = body.len().checked_sub(4).ok_or_else(bad)?;
        let len = u32::from_le_bytes(body.get(at..).and_then(|b| b.try_into().ok()).ok_or_else(bad)?) as usize;
        let start = at.checked_sub(len).ok_or_else(bad)?;
        let mut r = Reader::new(body.get(start..at).ok_or_else(bad)?);
        let activated = r.bool()?;
        let has_origin = r.bool()?;
        let (a, p) = (r.u64()?, r.u64()?);
        let pc = r.u32()? as u16;
        let icount = r.u64()?;
        let (iram, sfr) = (r.bytes()?.to_vec(), r.bytes()?.to_vec());
        let (in_service, bank) = (r.bool()?, r.u32()? as usize);
        let xdata = r.bytes()?.to_vec();
        let serial = if r.bool()? { Some(super::serial_codec::decode(r.bytes()?)?) } else { None };
        if iram.len() != 256 || sfr.len() != 128 || xdata.len() != XDATA || bank >= link.core.code().len() {
            return Err(invalid("sizes"));
        }
        let mut front = link.front.borrow().clone();
        front.decode_state(&mut r)?;
        r.done()?;
        let origin = has_origin.then_some((a, p));
        Ok((
            body.get(..start).ok_or_else(bad)?,
            Some(Decoded { activated, origin, pc, icount, iram, sfr, in_service, bank, xdata, serial, front }),
        ))
    }

    /// Puts a decoded footer back.
    pub(crate) fn pm_restore(&mut self, d: Option<Decoded>) -> EmuResult<()> {
        let (Some(d), Some(link)) = (d, self.pm_link.as_mut()) else { return Ok(()) };
        let c = &mut link.core;
        (c.pc, c.icount, c.in_service) = (d.pc, d.icount, d.in_service);
        c.iram.copy_from_slice(&d.iram);
        c.sfr.copy_from_slice(&d.sfr);
        c.select_bank(d.bank);
        for (i, b) in d.xdata.iter().enumerate() {
            c.xdata_mut().write(Addr::new(i as u32), Width::Byte, u32::from(*b))?;
        }
        if let Some(s) = d.serial {
            c.serial_restore(s);
        }
        link.shared.activated.set(d.activated);
        link.origin = d.origin;
        // The delay total is not part of a snapshot: count from where this machine stands.
        link.delayed_seen = self.shared.delayed.get();
        *link.front.borrow_mut() = d.front;
        Ok(())
    }
}
