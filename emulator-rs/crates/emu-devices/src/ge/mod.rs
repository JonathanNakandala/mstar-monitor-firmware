//! The 2D engine (bank 0x1028) as a register port: it keeps its own latch, answers the status word, loads the palette
//! and, on a store to the command register, draws into emulated DRAM. Opt-in: a machine has it only after
//! `Machine::add_port(Box::new(Ge::new(m.map.dram(), state)))`, best done at power-on (the set-up writes and the palette
//! come during the boot). Ports are not part of a snapshot.
//!
//! Where it comes from: the meaning of the registers, the command bits and the format codes follow driver code for
//! another `MStar` chip. The Dell firmware sets up and draws with the same registers, and the menus come out right [C].
//! The arithmetic inside the engine (filtering, rounding, alpha) and the palette load are inferred [I]: no pixel was
//! compared with a monitor, and no menu seen so far draws from the palette. A fill with a colour gradient is
//! approximate, and counted apart so that every report can say so: see [`gradient`].

mod blit;
mod footprint;
pub mod gradient;
pub(crate) mod pixel;
#[cfg(test)]
mod tests;

use emu_bus::{MmioPort, SharedRam};
use emu_core::EmuResult;
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// First register byte of bank 0x1028.
pub const BASE: u32 = 0xA020_5000;
/// Bytes of the bank: register n (16 bit) is at `4 * n`.
pub const LEN: u32 = 0x200;
/// Offset of the command register (0x60).
const CMD: u32 = 0x60 * 4;
/// Offset of the palette control register (0x2F).
const CLUT_CTRL: u32 = 0x2F * 4;
/// The idle status the profiles already serve: all queue slots free, not busy.
const IDLE: u32 = 0xF880;
/// Offset of the status register (0x07).
const STATUS: u32 = 0x07 * 4;

/// The registers of one command.
#[derive(Clone, Debug)]
pub struct Regs(pub [u16; 128]);

impl Regs {
    /// Register n, zero-extended.
    #[must_use]
    pub fn r(&self, n: usize) -> u32 {
        self.0.get(n).map_or(0, |v| u32::from(*v))
    }

    /// Two registers as a low, high pair.
    #[must_use]
    pub fn pair(&self, n: usize) -> u32 {
        self.r(n) | self.r(n + 1) << 16
    }

    /// Register n as a signed coordinate (16 bit).
    #[must_use]
    pub fn s(&self, n: usize) -> i32 {
        i32::from(self.r(n) as u16 as i16)
    }
}

/// Most commands kept in the log.
const LOG_CAP: usize = 1_000_000;

/// The shape of a buffer the engine drew into, from the commands that wrote it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Buffer {
    /// Bytes per row.
    pub pitch: u32,
    /// Format code.
    pub format: u32,
    /// Rows written so far.
    pub height: u32,
}

impl Buffer {
    /// Pixels per row (0 for a format the model does not have).
    #[must_use]
    pub fn width(&self) -> u32 {
        pixel::bits(self.format).map_or(0, |b| self.pitch * 8 / b)
    }
}

/// One executed command.
#[derive(Clone, Debug)]
pub struct Command {
    /// The registers when the command was stored.
    pub regs: Regs,
    /// Why nothing (or only part) was drawn, if so.
    pub skipped: Option<&'static str>,
    /// Pixels stored.
    pub pixels: u32,
}

impl Command {
    /// True if this command drew a colour gradient (approximate, see [`gradient`]).
    #[must_use]
    pub fn drew_gradient(&self) -> bool {
        self.skipped.is_none() && gradient::is_gradient(self.regs.r(0x60))
    }
}

/// What the engine holds.
#[derive(Debug)]
pub struct State {
    bytes: [u8; LEN as usize],
    /// The palette of 8-bit sources.
    pub clut: [u32; 256],
    /// The log, in order.
    pub commands: Vec<Command>,
    /// Gradients drawn, also those whose commands were taken out of the log.
    pub gradients: u64,
    /// Number of palette entries loaded.
    pub clut_loads: u64,
    /// Destination buffers by DRAM address.
    pub buffers: BTreeMap<u32, Buffer>,
    /// Diagnostic: sample stretched bitmaps with the nearest pixel instead of the filter the command asks for.
    pub nearest: bool,
}

impl Default for State {
    fn default() -> Self {
        Self {
            bytes: [0; LEN as usize],
            clut: [0; 256],
            commands: Vec::new(),
            gradients: 0,
            clut_loads: 0,
            buffers: BTreeMap::new(),
            nearest: false,
        }
    }
}

impl State {
    /// The registers now.
    #[must_use]
    pub fn regs(&self) -> Regs {
        let mut r = [0u16; 128];
        for (n, v) in r.iter_mut().enumerate() {
            let at = 4 * n;
            *v = u16::from_le_bytes([
                self.bytes.get(at).copied().unwrap_or(0),
                self.bytes.get(at + 1).copied().unwrap_or(0),
            ]);
        }
        Regs(r)
    }

    fn note_buffer(&mut self, r: &Regs) {
        let rows = (r.s(0x6B).min(r.s(0x58)) + 1).clamp(0, 8192) as u32;
        let (pitch, format) = (r.r(0x33), r.r(0x34) >> 8 & 0x1f);
        let b = self.buffers.entry(r.pair(0x26)).or_insert(Buffer { pitch, format, height: 0 });
        if (b.pitch, b.format) != (pitch, format) {
            *b = Buffer { pitch, format, height: 0 };
        }
        b.height = b.height.max(rows);
    }

    /// Commands by (primitive, source format, destination format, outcome).
    #[must_use]
    pub fn summary(&self) -> BTreeMap<(u32, u32, u32, &'static str), (u64, u64)> {
        let mut out = BTreeMap::new();
        for c in &self.commands {
            let key = (
                c.regs.r(0x60) >> 4 & 7,
                c.regs.r(0x34) & 0x1f,
                c.regs.r(0x34) >> 8 & 0x1f,
                c.skipped.unwrap_or(if c.drew_gradient() { "gradient, approximate" } else { "drawn" }),
            );
            let e: &mut (u64, u64) = out.entry(key).or_default();
            e.0 += 1;
            e.1 += u64::from(c.pixels);
        }
        out
    }
}

/// The port. `state` is shared with the caller.
pub struct Ge {
    dram: SharedRam,
    state: Rc<RefCell<State>>,
}

impl Ge {
    /// An engine drawing into `dram`.
    #[must_use]
    pub fn new(dram: SharedRam, state: Rc<RefCell<State>>) -> Self {
        Self { dram, state }
    }
}

impl std::fmt::Debug for Ge {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Ge").finish_non_exhaustive()
    }
}

impl MmioPort for Ge {
    fn removable(&self) -> bool {
        true
    }

    fn owns(&self, addr: u32) -> bool {
        (BASE..BASE + LEN).contains(&addr)
    }

    fn read(&mut self, addr: u32, size: u32) -> EmuResult<u32> {
        let at = addr - BASE;
        let state = self.state.borrow();
        let mut v = 0;
        for i in 0..size.min(4) {
            let p = at + i;
            let byte = match p {
                STATUS => IDLE as u8,
                p if p == STATUS + 1 => (IDLE >> 8) as u8,
                p => state.bytes.get(p as usize).copied().unwrap_or(0),
            };
            v |= u32::from(byte) << (8 * i);
        }
        Ok(v)
    }

    fn write(&mut self, addr: u32, size: u32, value: u32) -> EmuResult<()> {
        let at = addr - BASE;
        let mut state = self.state.borrow_mut();
        for i in 0..size.min(4) {
            if let Some(b) = state.bytes.get_mut((at + i) as usize) {
                *b = (value >> (8 * i)) as u8;
            }
        }
        let hits = |reg: u32| (at..at + size).contains(&reg);
        if hits(CLUT_CTRL + 1) {
            let r = state.regs();
            if r.r(0x2F) & 0x100 != 0 {
                let i = (r.r(0x2F) & 0xff) as usize;
                if let Some(slot) = state.clut.get_mut(i) {
                    *slot = r.pair(0x2D);
                    state.clut_loads += 1;
                }
            }
        }
        if hits(CMD) {
            let regs = state.regs();
            let clut = state.clut;
            let nearest = state.nearest;
            // A command that runs off the end of DRAM (garbage registers) is noted, not fatal.
            let out = self
                .dram
                .with(|ram| blit::run(ram, &regs, &clut, nearest))
                .unwrap_or(blit::Outcome { skipped: Some("outside DRAM"), pixels: 0 });
            if out.skipped.is_none() {
                footprint::note(&self.dram, &regs);
                state.note_buffer(&regs);
            }
            let command = Command { regs, skipped: out.skipped, pixels: out.pixels };
            state.gradients += u64::from(command.drew_gradient());
            if state.commands.len() < LOG_CAP {
                state.commands.push(command);
            }
        }
        Ok(())
    }
}
