//! The boot in the emulator, with the screen sampled as it goes.
//!
//! The animation plays on an ordinary power-on. Emulated delays return at once, so sampling by instruction count
//! misses frames; [`passes`] stops on each turn of the painter's loop instead. Timing is therefore not shown.

use crate::{Error, Result};
use emu_machine::{Machine, Screen, embedded};

/// Run address in stock `M2T102` of the return from the frame draw in the logo painter (listing label `0x295f09`).
const AFTER_DRAW: u32 = 0x0029_9709;
/// Passes of the painter's loop.
pub const PASSES: usize = 51;

/// One distinct screen.
#[derive(Debug)]
pub struct Shot {
    /// Colour gradients the engine drew so far: these parts are approximate.
    pub gradients: u64,
    /// Instructions run when it was sampled.
    pub icount: u64,
    /// The panel picture.
    pub screen: Screen,
}

impl Shot {
    /// The `size` square in the middle of the screen, over black, as opaque RGBA.
    #[must_use]
    pub fn centre(&self, size: usize) -> Vec<u8> {
        let (w, h) = (self.screen.width as usize, self.screen.height as usize);
        let (left, top) = (w.saturating_sub(size) / 2, h.saturating_sub(size) / 2);
        let pixels = self.screen.rgba.as_chunks::<4>().0;
        pixels
            .chunks_exact(w.max(1))
            .skip(top)
            .take(size)
            .flat_map(|row| row.iter().skip(left).take(size))
            .flat_map(|&[r, g, b, a]| {
                let over = |v: u8| (u32::from(v) * u32::from(a) / 255) as u8;
                [over(r), over(g), over(b), 255]
            })
            .collect()
    }
}

fn emu(e: impl std::fmt::Display) -> Error {
    Error::Emulator(e.to_string())
}

/// The stretch of the boot that is sampled.
#[derive(Debug, Clone, Copy)]
pub struct Sampling {
    /// First instruction at which the screen is looked at.
    pub from: u64,
    /// Instructions to run in all.
    pub limit: u64,
    /// Instructions between two looks.
    pub slice: u64,
}

fn machine(flash: &[u8]) -> Result<Machine> {
    let board = embedded("dell-up2718q").map_err(emu)?;
    Machine::from_board(flash, board).map_err(emu)
}

/// The block in which the decompressor gives up, and the address of its `bn.sw` there.
const INFLATE_ERROR: u32 = 0x002d_fcbf;
const INFLATE_ERROR_STORE: u32 = 0x002d_fccb;

/// What a boot did.
#[derive(Debug, Clone, Copy)]
pub struct Booted {
    /// Instructions until the application's main loop was first entered.
    pub icount: u64,
    /// Times the decompressor reported a bad stream on the way.
    pub inflate_errors: u32,
}

/// Runs to `stop`. When the decompressor fails, the firmware stores `0xbeef` to the word `0xbf206704`, which the
/// emulator does not map; that one store is skipped (nothing is read or recorded) and counted.
fn run_to(m: &mut Machine, stop: u32, limit: u64, errors: &mut u32) -> Result<()> {
    loop {
        match m.run_until(&[stop], limit) {
            Ok(_) => return Ok(()),
            Err(_) if m.cpu.pc == INFLATE_ERROR && *errors < 64 => {
                *errors += 1;
                let regs = m.cpu.r;
                m.set_registers(&regs, Some(INFLATE_ERROR_STORE + 3));
            }
            Err(e) => return Err(emu(format!("{e} at pc {:#x}, instruction {}", m.cpu.pc, m.cpu.icount))),
        }
    }
}

/// Where the painter expects the container header (`0x09881000`, uncached alias), and how much of it is zeroed.
const HEADER_BUFFER: u32 = 0x8988_1000;
const HEADER_LEN: usize = 0x100;

/// What DRAM holds in the header buffer before the boot.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Buffer {
    /// The emulator's fill byte for never-written DRAM: a garbage bitmap count if nothing overwrites it.
    Filled,
    /// Zeros: a count of none.
    Zeroed,
}

/// Boots `flash` to the application's main loop.
///
/// # Errors
/// An image the machine refuses, an emulator stop, or `limit` instructions without getting there.
pub fn main_loop(flash: &[u8], buffer: Buffer, limit: u64) -> Result<Booted> {
    let mut m = machine(flash)?;
    let at = m.main_loop().map_err(emu)?;
    if buffer == Buffer::Zeroed {
        m.write_memory(HEADER_BUFFER, &[0; HEADER_LEN]).map_err(emu)?;
    }
    let mut inflate_errors = 0;
    run_to(&mut m, at, limit, &mut inflate_errors)?;
    Ok(Booted { icount: m.cpu.icount, inflate_errors })
}

/// The screen after each pass of the logo painter's loop.
///
/// # Errors
/// An image the machine refuses, an emulator stop, or a pass that is not reached within `limit` instructions.
pub fn passes(flash: &[u8], limit: u64) -> Result<Vec<Shot>> {
    let mut m = machine(flash)?;
    let mut view = m.attach_engine_view().map_err(emu)?;
    let mut shots = Vec::with_capacity(PASSES);
    let mut errors = 0;
    for pass in 0..PASSES {
        run_to(&mut m, AFTER_DRAW, limit, &mut errors).map_err(|e| emu(format!("pass {pass}: {e}")))?;
        view.note_writes(&mut m);
        view.trim_commands();
        let (screen, _) = view.screen(&m);
        shots.push(Shot { icount: m.cpu.icount, gradients: view.gradients(), screen });
        m.step(1).map_err(emu)?;
    }
    Ok(shots)
}

/// Boots `flash` and returns each sampled screen that differs from the one before.
///
/// # Errors
/// An image the machine refuses, or an emulator stop.
pub fn boot(flash: &[u8], at: Sampling) -> Result<Vec<Shot>> {
    let mut m = machine(flash)?;
    let mut view = m.attach_engine_view().map_err(emu)?;
    let mut shots: Vec<Shot> = Vec::new();
    while m.cpu.icount < at.limit {
        let before = m.cpu.icount;
        let n = if before < at.from { (at.from - before).min(10_000_000) } else { at.slice.max(1) };
        m.step(n).map_err(|e| emu(format!("{e} at pc {:#x}, instruction {}", m.cpu.pc, m.cpu.icount)))?;
        if m.cpu.icount == before {
            break;
        }
        view.note_writes(&mut m);
        view.trim_commands();
        if m.cpu.icount < at.from {
            continue;
        }
        let (screen, _) = view.screen(&m);
        let lit = screen.rgba.as_chunks::<4>().0.iter().any(|&[r, g, b, _]| r | g | b != 0);
        if lit && shots.last().is_none_or(|s| s.screen.rgba != screen.rgba) {
            shots.push(Shot { icount: m.cpu.icount, gradients: view.gradients(), screen });
        }
    }
    Ok(shots)
}
