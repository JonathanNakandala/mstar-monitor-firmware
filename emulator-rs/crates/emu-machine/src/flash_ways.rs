//! Reading flash above 8 MiB, ways A, B and C:
//! the Rust port of the probes of the reference emulator's `flashread`.
//!
//! The stock code runs; what is faked is what the chip side answers. Way C (the window read, flag byte untouched) and
//! way B (the size word raised) load from the window at `0xC000_0000`; whether the real window decodes addresses above
//! 8 MiB is unknown, so `MapControl::set_window_mask` chooses between the two cases. Way A (flag byte 0) drives the
//! serial flash controller registers, `emu_devices::spi_flash::SpiFlashController`, a guess at them from the driver's own
//! accesses (`lag`: the data register still shows the previous byte). These are model results, not measurements.

use crate::machine::Machine;
use emu_bus::MmioPort;
use emu_core::{EmuError, EmuResult};
use emu_devices::spi_flash::{BASE, SIZE, SpiFlashController};
use std::cell::RefCell;
use std::rc::Rc;
use std::sync::Arc;

/// `(flash offset, length, destination) -> 1`; no size check.
pub const WRAPPER: u32 = 0x2A_3B24;
/// Way A is chosen when this byte is 0.
pub const WAY_A_FLAG: u32 = 0x3F_E468;
/// The size word `flash_read` compares with.
pub const SIZE_WORD: u32 = 0x52_EF8C;
/// A buffer inside the heap the loader reserves.
pub const READ_BUFFER: u32 = 0x53_2600;
/// The probe module reads here (it is above 8 MiB).
pub const PROBE_AT: u32 = 0xA0_3000;
/// Stock instruction budget of one call.
pub const CALL_LIMIT: u64 = 3_000_000;

/// The controller as a register-space port; the machine and the caller share it.
struct SpiPort(Rc<RefCell<SpiFlashController>>);

impl MmioPort for SpiPort {
    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + SIZE).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let width =
            emu_core::Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument("size".into()))?;
        emu_bus::Region::read(&mut *self.0.borrow_mut(), addr - BASE, width)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let width =
            emu_core::Width::from_bytes(size as usize).ok_or_else(|| EmuError::InvalidArgument("size".into()))?;
        emu_bus::Region::write(&mut *self.0.borrow_mut(), addr - BASE, width, value)
    }

    fn removable(&self) -> bool {
        true
    }
}

/// What a probe saw.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Read {
    /// The function's return value (r3).
    pub result: u32,
    /// The buffer after the call.
    pub data: Vec<u8>,
    /// Bytes the SPI controller was asked for since its last command (way A only).
    pub requests: u64,
}

/// Calls `entry` on a booted application and restores registers, flags and pc afterwards. The wrapper and `flash_read`
/// take their arguments in a different order.
///
/// # Errors
/// As [`Machine::call`].
pub fn call(m: &mut Machine, entry: u32, offset: u32, length: u32) -> EmuResult<(u32, Vec<u8>)> {
    let saved = (m.cpu.r, m.cpu.f, m.cpu.pc);
    m.write_memory(READ_BUFFER, &vec![0x5A; length as usize])?;
    m.cpu.r[1] -= 0x200;
    let (second, third) = if entry == WRAPPER { (length, READ_BUFFER) } else { (READ_BUFFER, length) };
    let ended = m.call(entry, &[offset, second, third], &[], CALL_LIMIT);
    let out = ended.and_then(|_| Ok((m.cpu.r[3], m.read_memory(READ_BUFFER, length as usize)?)));
    (m.cpu.r, m.cpu.f, m.cpu.pc) = saved;
    out
}

/// Way A: the wrapper with the flag byte cleared for the one call, the controller attached.
///
/// # Errors
/// As [`call`].
pub fn way_a(m: &mut Machine, offset: u32, lag: bool, length: u32) -> EmuResult<Read> {
    let flash: Arc<[u8]> = Arc::from(&m.map.shared_flash().image()[..]);
    let port = Rc::new(RefCell::new(SpiFlashController::new(flash, lag)));
    m.add_port(Box::new(SpiPort(Rc::clone(&port))));
    let old = m.read_memory(WAY_A_FLAG, 1)?;
    m.write_memory(WAY_A_FLAG, &[0])?;
    let out = call(m, WRAPPER, offset, length);
    m.write_memory(WAY_A_FLAG, &old)?;
    m.remove_caller_ports();
    let (result, data) = out?;
    let requests = port.borrow().requests();
    Ok(Read { result, data, requests })
}

/// Way B: `flash_read` with its size word raised to 16 MiB.
///
/// # Errors
/// As [`call`].
pub fn way_b(m: &mut Machine, offset: u32, length: u32) -> EmuResult<Read> {
    m.write_memory(SIZE_WORD, &0x0100_0000u32.to_le_bytes())?;
    let flash_read = m.board.hooks.flash_read.ok_or_else(|| {
        emu_core::EmuError::InvalidArgument(format!("board {}: $.hooks.flash_read is not set", m.board.id))
    })?;
    let (result, data) = call(m, flash_read, offset, length)?;
    Ok(Read { result, data, requests: 0 })
}

/// Way C: the wrapper through the flash window.
///
/// # Errors
/// As [`call`].
pub fn way_c(m: &mut Machine, offset: u32, length: u32) -> EmuResult<Read> {
    let (result, data) = call(m, WRAPPER, offset, length)?;
    Ok(Read { result, data, requests: 0 })
}

/// What the probe module reports (`flashread.STATUSES`): 1 the pattern, 2 the driver returned failure, 3 other bytes.
#[must_use]
pub fn status(read: &Read, pattern: &[u8]) -> u8 {
    if read.result != 1 {
        2
    } else if read.data == pattern {
        1
    } else {
        3
    }
}

/// The probe: reads `pattern.len()` bytes at [`PROBE_AT`] by way `'A'` or `'C'` and judges them. `window_mask` is the
/// switch of the model (`0xFF_FFFF`: the window decodes the whole chip; `0x7F_FFFF`: it wraps at 8 MiB); it is restored.
///
/// # Errors
/// As [`call`]; `InvalidArgument` for another way.
pub fn probe(m: &mut Machine, way: char, lag: bool, window_mask: u32, pattern: &[u8]) -> EmuResult<u8> {
    let control = m.map.control();
    let old = control.window_mask();
    control.set_window_mask(window_mask);
    let length = pattern.len() as u32;
    let read = match way {
        'A' => way_a(m, PROBE_AT, lag, length),
        'C' => way_c(m, PROBE_AT, length),
        _ => Err(EmuError::InvalidArgument(format!("way {way}"))),
    };
    control.set_window_mask(old);
    Ok(status(&read?, pattern))
}
