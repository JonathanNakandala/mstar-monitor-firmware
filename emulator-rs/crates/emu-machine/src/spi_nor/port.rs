//! The registers the Dell flash write driver uses (its base, the word at `0x46A4F4`, is `0xA0000000` [C: run]): the command engine at
//! `0xA0001380` (field meanings read off the driver's accesses [I]), the program-mode bytes at `0xA00013E0`, the pin
//! bytes `PM 0x426` (to WP#, wiring [U]) and, only while a page program waits for its data, the BDMA engine at
//! `0xA0201200`. The second chip select (`+0x800`, SPI NAND) is not modelled.

use emu_bus::{MmioPort, Region, SharedFlash, SharedRam};
use emu_core::{EmuError, EmuResult};
use emu_devices::spi_nor::{Outcome, SpiNor};
use std::cell::RefCell;
use std::rc::Rc;

const BDMA: u32 = 0xA020_1200;
const BDMA_END: u32 = 0xA020_1240;
const FSP: u32 = 0xA000_1380;
const FSP_END: u32 = 0xA000_13C0;
/// Start register of the command engine.
pub(super) const FSP_START: u32 = FSP + 0x34;
const PROGRAM: u32 = 0xA000_13E0;
const PROGRAM_END: u32 = 0xA000_13E8;
/// PM register `0x426`; bit 0 is 1 while the driver may write [C], taken as the WP# level [I].
pub(super) const PIN: u32 = 0xA000_084C;

const READ_DATA: usize = 0x14;
const SIZE_01: usize = 0x28;
const SIZE_23: usize = 0x29;
const READ_SIZE: usize = 0x2C;
const START: usize = 0x34;
const DONE: usize = 0x38;
const CLEAR_DONE: usize = 0x3C;

/// Shared between the port and the machine's handle.
pub(super) struct Bus {
    pub chip: SpiNor,
    flash: SharedFlash,
    dram: SharedRam,
    fsp: [u8; 0x40],
    program: [u8; 8],
    bdma: [u8; 0x40],
    pub pin: u8,
    /// Address of a page program waiting for the BDMA data.
    pub pending: Option<u32>,
    /// Command-engine starts seen.
    pub transactions: u64,
}

fn byte_of(command: &[u8; 0x40], index: usize) -> u8 {
    command.get(4 * (index / 2) + (index & 1)).copied().unwrap_or(0)
}

impl Bus {
    pub(super) fn new(chip: SpiNor, flash: SharedFlash, dram: SharedRam, pin: u8) -> Self {
        let (fsp, program, bdma) = ([0; 0x40], [0; 8], [0; 0x40]);
        Self { chip, flash, dram, fsp, program, bdma, pin, pending: None, transactions: 0 }
    }

    /// Puts what the last operation changed into the machine's (in-memory) flash.
    fn write_back(&mut self, before: usize) -> EmuResult<()> {
        let changed: Vec<(u32, u32)> = self
            .chip
            .log
            .iter()
            .skip(before)
            .filter(|e| matches!(e.outcome, Outcome::Applied | Outcome::PowerLost) && e.length > 0)
            .map(|e| if e.length < 256 { (e.address & !0xFF, 256) } else { (e.address, e.length) })
            .collect();
        if changed.is_empty() {
            return Ok(());
        }
        let mut image = self.flash.with(<[u8]>::to_vec);
        for (address, length) in changed {
            let span = address as usize..address as usize + length as usize;
            // A chip erase spans opaque bytes only when there are none, so `bytes` answers for every applied change.
            if let (Some(to), Some(from)) = (image.get_mut(span), self.chip.bytes(address, length)) {
                to.copy_from_slice(from);
            }
        }
        self.flash.replace(&image)
    }

    fn transaction(&mut self, command: &[u8], read: usize) -> EmuResult<Vec<u8>> {
        self.chip.wp_high = self.pin & 1 != 0;
        let before = self.chip.log.len();
        let reply = self.chip.transaction(command, read);
        self.write_back(before)?;
        Ok(reply)
    }

    /// The command engine starts: up to four commands, one chip-select period each, of the lengths in the size nibbles.
    fn start(&mut self) -> EmuResult<()> {
        self.transactions += 1;
        let sizes = [self.fsp[SIZE_01], self.fsp[SIZE_23]].map(|b| [b & 0x0F, b >> 4]);
        let read = usize::from(self.fsp[READ_SIZE] & 0x0F);
        let programming = self.program[5] & 0x10 != 0;
        let mut at = 0;
        let mut reply = Vec::new();
        for size in sizes.concat().into_iter().map(usize::from).filter(|&n| n > 0) {
            let command: Vec<u8> = (at..at + size).map(|i| byte_of(&self.fsp, i)).collect();
            at += size;
            if programming && command.first() == Some(&0x02) {
                let address = command.iter().skip(1).take(3).fold(0u32, |a, &b| a << 8 | u32::from(b));
                self.pending = Some(address);
                continue;
            }
            let wanted = if matches!(command.first(), Some(0x05 | 0x15 | 0x9F | 0x03 | 0xAB)) { read } else { 0 };
            let got = self.transaction(&command, wanted)?;
            if wanted > 0 {
                reply = got;
            }
        }
        for (i, value) in reply.into_iter().enumerate().take(10) {
            if let Some(cell) = self.fsp.get_mut(READ_DATA + 4 * (i / 2) + (i & 1)) {
                *cell = value;
            }
        }
        self.fsp[DONE] = 1;
        Ok(())
    }

    /// The BDMA start of a page program: the data comes from DRAM.
    fn finish_program(&mut self) -> EmuResult<()> {
        let Some(address) = self.pending.take() else { return Ok(()) };
        let word = |at: u32| load(&self.bdma, at, 2) | load(&self.bdma, at + 4, 2) << 16;
        let (source, length) = (word(0x10) & 0x0FFF_FFFF, word(0x20).min(0x1000));
        let mut command = vec![0x02];
        command.extend_from_slice(&address.to_be_bytes()[1..]);
        let head = command.len();
        command.resize(head + length as usize, 0);
        let data = command.get_mut(head..).unwrap_or_default();
        self.dram.with(|r| r.read_block(source, data))?;
        self.transaction(&command, 0).map(drop)
    }
}

/// The port.
pub(super) struct Port(pub Rc<RefCell<Bus>>);

fn store(cells: &mut [u8], at: u32, size: u32, value: u32) {
    for (cell, byte) in cells.iter_mut().skip(at as usize).zip(value.to_le_bytes()).take(size as usize) {
        *cell = byte;
    }
}

fn load(cells: &[u8], at: u32, size: u32) -> u32 {
    let mut bytes = [0u8; 4];
    for (to, from) in bytes.iter_mut().zip(cells.iter().skip(at as usize).take(size as usize)) {
        *to = *from;
    }
    u32::from_le_bytes(bytes)
}

impl MmioPort for Port {
    fn label(&self) -> &'static str {
        "SPI NOR flash"
    }

    fn owns(&self, addr: u32) -> bool {
        (FSP..FSP_END).contains(&addr)
            || (PROGRAM..PROGRAM_END).contains(&addr)
            || addr == PIN
            || ((BDMA..BDMA_END).contains(&addr) && self.0.borrow().pending.is_some())
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let bus = self.0.borrow();
        Ok(match addr {
            PIN => u32::from(bus.pin),
            FSP..FSP_END => load(&bus.fsp, addr - FSP, size),
            PROGRAM..PROGRAM_END => load(&bus.program, addr - PROGRAM, size),
            BDMA..BDMA_END => load(&bus.bdma, addr - BDMA, size),
            _ => return Err(EmuError::InvalidArgument(format!("flash port read at {addr:#x}"))),
        })
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let mut bus = self.0.borrow_mut();
        match addr {
            PIN => bus.pin = value as u8,
            FSP..FSP_END => {
                let at = (addr - FSP) as usize;
                store(&mut bus.fsp, addr - FSP, size, value);
                if at == CLEAR_DONE && value & 1 != 0 {
                    bus.fsp[DONE] = 0;
                } else if at == START && value & 1 != 0 {
                    bus.start()?;
                }
            }
            PROGRAM..PROGRAM_END => store(&mut bus.program, addr - PROGRAM, size, value),
            BDMA..BDMA_END => {
                store(&mut bus.bdma, addr - BDMA, size, value);
                if addr == BDMA && value & 1 != 0 {
                    bus.finish_program()?;
                }
            }
            _ => return Err(EmuError::InvalidArgument(format!("flash port write at {addr:#x}"))),
        }
        Ok(())
    }

    fn removable(&self) -> bool {
        true
    }
}
