//! The 8051's EEPROM routines, answered from the emulated part. The program bit-bangs I2C on pins that reach nothing in
//! the model, and the tail of its block write lies in the closed range (the last instructions before 0x2528 sit at
//! 0x2520 and up), so each routine is stubbed at its entry: a `RET` replaces the first byte and the access is made here.
//! R6:R7 is the EEPROM word address.

use emu_core::{Addr, Width};
use emu_devices::gpio_i2c::GpioI2c;
use emu_i8051::Cpu8051;

/// Read one byte into the generic pointer R3:R2:R1.
const READ: u16 = 0x37D6;
/// The same with the length in IRAM 0x3D:0x3E.
const READ_N: u16 = 0x37E5;
/// Write the byte in R5.
const WRITE_BYTE: u16 = 0x2ED0;
/// Block write: not answered, only recorded (no caller seen apart from the byte write).
const WRITE_BLOCK: u16 = 0x2407;
/// Block read: not answered, only recorded.
const READ_BLOCK: u16 = 0x2753;

/// Loads the receivers' HDCP keys through the key engine (bank 0). It is skipped, not modelled: it waits for that
/// hardware, which this emulator does not touch, and it sits on the way to an HDMI wake.
const SKIPPED_KEY_LOAD: usize = 0x9A9C;
/// Entries that are stubbed and answered.
pub(crate) const ENTRIES: [u16; 5] = [READ, READ_N, WRITE_BYTE, WRITE_BLOCK, READ_BLOCK];

/// One EEPROM access by the 8051.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PmEeprom {
    /// Entry address of the routine.
    pub routine: u16,
    /// EEPROM word address (R6:R7).
    pub address: u16,
    /// Bytes moved; 0 if the call was only recorded.
    pub length: u16,
    /// The first byte read or written.
    pub first: u8,
}

/// Puts the `RET`s into the code images.
pub(crate) fn patch(images: &mut [Vec<u8>]) {
    if let Some(b) = images.first_mut().and_then(|i| i.get_mut(SKIPPED_KEY_LOAD)) {
        *b = 0x22;
    }
    for image in images {
        for at in ENTRIES {
            if let Some(b) = image.get_mut(usize::from(at)) {
                *b = 0x22;
            }
        }
    }
}

fn register(core: &Cpu8051, n: usize) -> u8 {
    let psw = core.sfr.get(0xD0 - 0x80).copied().unwrap_or(0);
    core.iram.get(usize::from(psw >> 3 & 3) * 8 + n).copied().unwrap_or(0)
}

fn idata(core: &Cpu8051, at: usize) -> u8 {
    core.iram.get(at).copied().unwrap_or(0)
}

/// Makes the access of the routine `core` has just entered.
pub(crate) fn answer(core: &mut Cpu8051, eeprom: Option<&mut GpioI2c>) -> PmEeprom {
    let routine = core.pc;
    let address = u16::from_be_bytes([register(core, 6), register(core, 7)]);
    let mut call = PmEeprom { routine, address, length: 0, first: 0 };
    let Some(part) = eeprom else { return call };
    let part = part.slave_mut();
    match routine {
        WRITE_BYTE => {
            call.first = register(core, 5);
            call.length = 1;
            part.store(usize::from(address), call.first);
        }
        READ | READ_N => {
            let length = if routine == READ { 1 } else { u16::from_be_bytes([idata(core, 0x3D), idata(core, 0x3E)]) };
            let (kind, to) = (register(core, 3), u16::from_be_bytes([register(core, 2), register(core, 1)]));
            for i in 0..length {
                let byte = part.data().get(usize::from(address.wrapping_add(i))).copied().unwrap_or(0xFF);
                if i == 0 {
                    call.first = byte;
                }
                let at = to.wrapping_add(i);
                match kind {
                    // Keil generic pointer: 0 data/idata, 1 xdata.
                    0 => {
                        if let Some(b) = core.iram.get_mut(usize::from(at & 0xFF)) {
                            *b = byte;
                        }
                    }
                    1 => drop(core.xdata_mut().write(Addr::new(u32::from(at)), Width::Byte, u32::from(byte))),
                    _ => return call,
                }
                call.length = i + 1;
            }
        }
        _ => {}
    }
    call
}
