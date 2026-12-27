//! The second rule family's menus (KTC M27P20P, Cooler Master GP27U): cells in the scaler OSD engine (banks 0x101c to
//! 0x101e). The firmware composes text, icons and colours itself and stores them into font, cell and palette memory, so
//! the picture is the model [`engine::Engine`] fed with those stores **from power-on** (the palette and part of the font
//! are written before the first main-loop call). Rules and their grades are in the comments of each module.

pub mod engine;
pub mod render;

use crate::render::Canvas;
use emu_core::EmuResult;
use emu_machine::{BOOT_LIMIT, Board, Machine, WATCH_WRITE, WatchAction, WatchHit};
use engine::Engine;

/// First MMIO byte.
pub const MMIO: u32 = 0xA000_0000;
/// Register handle of the first byte of the engine's banks.
pub const FIRST_HANDLE: u32 = 0x10_1c00;
/// First MMIO byte of the engine's banks (0x101c to 0x101e).
pub const PORTS: u32 = 0xA020_3800;
/// Length of the engine's banks in MMIO bytes.
pub const PORTS_LEN: u32 = 0x600;
/// Stores kept between two [`drain`] calls.
const CAP: usize = 8_000_000;

/// One store.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Write {
    /// pc of the block that stored.
    pub pc: u32,
    /// Byte address.
    pub addr: u32,
    /// Width in bytes.
    pub size: u8,
    /// Value.
    pub value: u32,
}

impl From<&WatchHit> for Write {
    fn from(h: &WatchHit) -> Self {
        Self { pc: h.pc, addr: h.addr, size: h.size, value: h.value.unwrap_or(0) }
    }
}

impl Write {
    /// The store as `(register handle, byte)` pairs.
    pub fn bytes(&self) -> impl Iterator<Item = (u32, u8)> + '_ {
        (0..u32::from(self.size.min(4)))
            .map(|i| (engine::handle(self.addr.wrapping_add(i)), (self.value >> (8 * i)) as u8))
    }
}

/// Watches the engine's banks. The watch changes nothing on the machine; [`drain`] takes what it saw. Put it on a machine
/// at power-on, or the picture lacks the boot uploads.
///
/// # Errors
/// As [`Machine::add_watch`].
pub fn watch(m: &mut Machine) -> EmuResult<()> {
    m.set_watch_cap(CAP);
    m.add_watch(PORTS, PORTS_LEN, WATCH_WRITE, WatchAction::Log).map(drop)
}

/// The stores into the engine's banks since the last call, as (offset from [`FIRST_HANDLE`], value). Takes and clears all
/// watch hits of the machine; only [`watch`]'s are kept.
pub fn drain(m: &mut Machine) -> Vec<(u16, u8)> {
    let out = m
        .watch_hits()
        .iter()
        .flat_map(|h| Write::from(h).bytes().collect::<Vec<_>>())
        .filter_map(|(h, v)| {
            let off = h.checked_sub(FIRST_HANDLE)?;
            (off < PORTS_LEN / 2).then_some((off as u16, v))
        })
        .collect();
    m.clear_watch_hits();
    out
}

/// Boots `flash` from power-on to the first main-loop call with the watch in place: the machine, and the stores made on
/// the way (palette, engine setup, part of the font). A snapshot restore would not have them.
///
/// # Errors
/// The emulator's error text.
pub fn boot(flash: &[u8], board: Board) -> Result<(Machine, Vec<(u16, u8)>), String> {
    let mut m = Machine::from_board(flash, board).map_err(|e| e.to_string())?;
    let stores = boot_machine(&mut m)?;
    Ok((m, stores))
}

/// As [`boot`] for a machine at power-on that the caller built (with opt-in models on it).
///
/// # Errors
/// The emulator's error text.
pub fn boot_machine(m: &mut Machine) -> Result<Vec<(u16, u8)>, String> {
    watch(m).map_err(|e| e.to_string())?;
    m.main_loop().and_then(|at| m.run_until(&[at], BOOT_LIMIT)).map_err(|e| format!("boot: {e}"))?;
    Ok(drain(m))
}

/// The engine's picture on its own canvas, and the number of cells whose glyph was never stored.
#[must_use]
pub fn picture(engine: &Engine) -> (Canvas, usize) {
    let (f, missing) = engine.render();
    (Canvas { w: f.w, h: f.h, buf: f.rgba }, missing)
}

/// Stores as bytes for the log: offset (big endian) and value.
#[must_use]
pub fn pack(stores: &[(u16, u8)]) -> Vec<u8> {
    stores.iter().flat_map(|&(o, b)| [(o >> 8) as u8, o as u8, b]).collect()
}

/// The reverse of [`pack`].
#[must_use]
pub fn unpack(bytes: &[u8]) -> Vec<(u16, u8)> {
    bytes.chunks_exact(3).filter_map(|c| Some((u16::from_be_bytes([*c.first()?, *c.get(1)?]), *c.get(2)?))).collect()
}
