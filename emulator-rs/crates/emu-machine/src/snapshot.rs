//! Snapshot and restore: everything that changes while running, as bytes, so
//! scenarios can share one boot. DRAM is saved as the pages that were ever written (4 KiB each, about 27 MB for a booted
//! application), SRAM whole, the rest as small tables. Hooks and the strict table are not part of it (they are build
//! configuration); the strict mode's touched-address record and the poll counts are not kept.

use crate::dma::DmaState;
use crate::machine::Machine;
use emu_aeon_exec::CpuState;
use emu_bus::{Ram, XC_BANK, XcLatch};
use emu_core::{Addr, EmuError, EmuResult, Width};
use emu_devices::Device;
use emu_devices::codec::{Reader, Writer};
use std::collections::{BTreeMap, BTreeSet};

const MAGIC: u32 = 0x4E53_4D45; // "EMSN"
pub(crate) const VERSION: u32 = 1;
const SRAM: Addr = Addr::new(0xB000_0000);
const SRAM_SIZE: usize = 0x1_0000;

fn invalid(what: &str) -> EmuError {
    EmuError::InvalidImage(format!("snapshot: {what}"))
}

fn put_count(w: &mut Writer, n: usize) {
    w.u32(u32::try_from(n).unwrap_or(u32::MAX));
}

fn write_cpu(w: &mut Writer, c: &CpuState) {
    c.r.iter().for_each(|v| {
        w.u32(*v);
    });
    c.f.iter().for_each(|v| {
        w.u8(*v);
    });
    w.u32(c.pc).u64(c.icount).u64(c.next_event);
    put_count(w, c.sprs.len());
    c.sprs.iter().for_each(|(k, v)| {
        w.u32(u32::from(*k)).u32(*v);
    });
    put_count(w, c.spr_writes.len());
    c.spr_writes.iter().for_each(|(k, v)| {
        w.u32(u32::from(*k)).u64(*v);
    });
    put_count(w, c.executed.len());
    c.executed.iter().for_each(|(a, b, n)| {
        w.u32(*a).u32(*b).u8(*n);
    });
}

fn read_cpu(r: &mut Reader<'_>) -> EmuResult<CpuState> {
    let mut regs = [0u32; 32];
    for v in &mut regs {
        *v = r.u32()?;
    }
    let f = [r.u8()?, r.u8()?, r.u8()?];
    let (pc, icount, next_event) = (r.u32()?, r.u64()?, r.u64()?);
    let sprs = (0..r.u32()?).map(|_| Ok((r.u32()? as u16, r.u32()?))).collect::<EmuResult<BTreeMap<_, _>>>()?;
    let spr_writes = (0..r.u32()?).map(|_| Ok((r.u32()? as u16, r.u64()?))).collect::<EmuResult<BTreeMap<_, _>>>()?;
    let executed = (0..r.u32()?).map(|_| Ok((r.u32()?, r.u32()?, r.u8()?))).collect::<EmuResult<Vec<_>>>()?;
    // the machine never leaves a tick pending (it delivers its own tick as a nested call), so none is stored
    Ok(CpuState { r: regs, f, pc, icount, next_event, sprs, spr_writes, executed, tick_pending: false })
}

/// Rebuilds the latch from `(key, byte)` pairs. A key in the XC window carries its sub-bank in bits 32 and up, and the
/// latch files a stored byte under the sub-bank selected at that moment, so the bank byte is stored before each of them.
fn build_latch(entries: &[(u64, u8)]) -> XcLatch {
    let mut latch = XcLatch::new();
    let banked = entries.iter().filter(|(k, _)| k >> 32 != 0);
    let mut any = false;
    for (key, byte) in banked {
        latch.store(XC_BANK, 1, u32::from((key >> 32) as u8));
        latch.store(*key as u32, 1, u32::from(*byte));
        any = true;
    }
    if any {
        latch.store(XC_BANK, 1, 0);
    }
    for (key, byte) in entries.iter().filter(|(k, _)| k >> 32 == 0 && *k != u64::from(XC_BANK)) {
        latch.store(*key as u32, 1, u32::from(*byte));
    }
    if let Some((_, byte)) = entries.iter().find(|(k, _)| *k == u64::from(XC_BANK)) {
        latch.store(XC_BANK, 1, u32::from(*byte));
    }
    latch
}

impl Machine {
    /// Everything that changes while running, as bytes (see the module docs). Restore with [`Machine::restore`] on a
    /// machine built from the same flash image with the same devices attached.
    #[must_use]
    pub fn snapshot(&self) -> Vec<u8> {
        let mut w = Writer::new();
        w.u32(MAGIC).u32(VERSION);
        write_cpu(&mut w, &self.cpu.state());
        w.u64(self.shared.skipped.get()).u64(self.shared.interrupts.get());
        let milestones = self.shared.milestones.borrow();
        put_count(&mut w, milestones.len());
        milestones.iter().for_each(|(n, i)| {
            w.bytes(n.as_bytes()).u64(*i);
        });
        let reads = self.shared.flash_reads.borrow();
        put_count(&mut w, reads.len());
        reads.iter().for_each(|(a, b, c)| {
            w.u32(*a).u32(*b).u32(*c);
        });
        w.bytes(self.shared.phase.borrow().as_bytes());
        let control = self.map.control();
        w.bool(control.xip()).bool(control.window_on()).u32(control.window_mask());
        put_count(&mut w, self.map.wild_reads().len());
        self.map.wild_reads().iter().for_each(|(a, n)| {
            w.u32(*a).u32(*n);
        });
        let mut sram = vec![0u8; SRAM_SIZE];
        let _ = self.map.read_block(SRAM, &mut sram);
        w.bytes(&sram);
        self.map.dram().with(|ram| {
            let resident: Vec<usize> = ram.resident().collect();
            put_count(&mut w, resident.len());
            for index in resident {
                w.u32(index as u32).bytes(ram.page(index).unwrap_or(&[]));
            }
        });
        let regs = self.regs.borrow();
        let latch: Vec<(u64, u8)> = regs.latch().iter().collect();
        put_count(&mut w, latch.len());
        for (k, b) in &latch {
            w.u64(*k).u8(*b);
        }
        put_count(&mut w, regs.read_before_write().len());
        regs.read_before_write().iter().for_each(|a| {
            w.u32(*a);
        });
        put_count(&mut w, regs.signal().len());
        regs.signal().iter().for_each(|(a, b)| {
            w.u32(*a).u8(*b);
        });
        w.bytes(regs.phase().as_bytes());
        self.dma.borrow().encode(&mut w);
        match &self.eeprom {
            Some(port) => w.bool(true).bytes(&port.borrow().snapshot()),
            None => w.bool(false),
        };
        self.events_trailer(&mut w);
        self.watchdog_footer(self.timer_footer(self.pm_footer(w.finish())))
    }

    /// Puts back a snapshot of [`Machine::snapshot`]. The input is checked completely before anything changes, so a bad
    /// snapshot leaves the machine as it was.
    ///
    /// # Errors
    /// `InvalidImage` for a snapshot that is truncated, from another version, or made with different devices attached.
    pub fn restore(&mut self, data: &[u8]) -> EmuResult<()> {
        let (data, watchdog) = self.watchdog_decode(data)?;
        let (data, timer) = self.timer_decode(data)?;
        let (data, pm) = self.pm_decode(data)?;
        let mut r = Reader::new(data);
        if (r.u32()?, r.u32()?) != (MAGIC, VERSION) {
            return Err(invalid("not a snapshot of this version"));
        }
        let cpu = read_cpu(&mut r)?;
        let (skipped, interrupts) = (r.u64()?, r.u64()?);
        let text = |b: &[u8]| String::from_utf8(b.to_vec()).map_err(|_| invalid("bad text"));
        let milestones = (0..r.u32()?).map(|_| Ok((text(r.bytes()?)?, r.u64()?))).collect::<EmuResult<Vec<_>>>()?;
        let flash_reads = (0..r.u32()?).map(|_| Ok((r.u32()?, r.u32()?, r.u32()?))).collect::<EmuResult<Vec<_>>>()?;
        let phase = text(r.bytes()?)?;
        let (xip, window_on, window_mask) = (r.bool()?, r.bool()?, r.u32()?);
        let wild = (0..r.u32()?).map(|_| Ok((r.u32()?, r.u32()?))).collect::<EmuResult<BTreeMap<_, _>>>()?;
        let sram = r.bytes()?;
        if sram.len() != SRAM_SIZE {
            return Err(invalid("SRAM size"));
        }
        let pages = (0..r.u32()?).map(|_| Ok((r.u32()? as usize, r.bytes()?))).collect::<EmuResult<Vec<_>>>()?;
        let latch = (0..r.u32()?).map(|_| Ok((r.u64()?, r.u8()?))).collect::<EmuResult<Vec<_>>>()?;
        let rbw = (0..r.u32()?).map(|_| r.u32()).collect::<EmuResult<BTreeSet<_>>>()?;
        let signal = (0..r.u32()?).map(|_| Ok((r.u32()?, r.u8()?))).collect::<EmuResult<BTreeMap<_, _>>>()?;
        let reg_phase = text(r.bytes()?)?;
        let dma = DmaState::decode(&mut r)?;
        let eeprom = if r.bool()? { Some(r.bytes()?) } else { None };
        let events = self.events_decode(&mut r)?;
        r.done()?;
        if eeprom.is_some() != self.eeprom.is_some() {
            return Err(invalid("the EEPROM attachment differs"));
        }
        if let (Some(bytes), Some(port)) = (eeprom, &self.eeprom) {
            port.borrow_mut().restore(bytes)?;
        }
        self.map.dram().with(|ram| -> EmuResult<()> {
            ram.clear();
            pages.iter().try_for_each(|(index, page)| ram.set_page(*index, page))
        })?;
        for (i, byte) in sram.iter().enumerate() {
            self.map.write(Addr::new(SRAM.get() + i as u32), Width::Byte, u32::from(*byte))?;
        }
        let control = self.map.control();
        control.set_xip(xip);
        control.set_window_on(window_on);
        control.set_window_mask(window_mask);
        self.map.set_wild_reads(wild);
        self.cpu.restore(&cpu);
        self.timer_restore(timer);
        self.watchdog_restore(watchdog);
        self.observers_restored();
        self.shared.skipped.set(skipped);
        self.shared.interrupts.set(interrupts);
        *self.shared.milestones.borrow_mut() = milestones;
        *self.shared.flash_reads.borrow_mut() = flash_reads;
        *self.shared.phase.borrow_mut() = phase;
        self.regs.borrow_mut().restore_state(build_latch(&latch), rbw, signal.clone(), &reg_phase);
        self.events_restore(events, signal);
        self.irq_reset();
        *self.dma.borrow_mut() = dma;
        self.pm_restore(pm)
    }
}

/// Number of DRAM pages a snapshot carries (for reports).
#[must_use]
pub fn dram_pages(machine: &Machine) -> usize {
    machine.map.dram().with(|ram: &mut Ram| ram.resident_pages())
}
