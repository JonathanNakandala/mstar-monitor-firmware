//! The shared state behind an `Emu8051` handle: the XDATA memory (plain RAM, or a caller-provided model), the ordered
//! event log of XDATA reads, XDATA writes and SFR writes, and the `Region` and `SfrDevice` views of it.
//!
//! The CPU's XDATA bus maps one [`ModelRegion`] over 0..0xFFFF. With no model it is plain RAM that reads 0 until written
//! (as `Cpu8051::new`). With a model, every `MOVX` read and write is served by the caller's function, which is how the
//! SDCC harness gives routines a seeded register model. Caller pokes (`emu8051_write` space 2) bypass the model and the log.

// Every slice below is bounds-checked first (`check`, `min` with the length, fixed-size arrays), so indexing cannot fail.
#![allow(clippy::indexing_slicing)]

use emu_bus::{Ram, Region};
use emu_core::{EmuError, EmuResult, Width};
use emu_i8051::SfrDevice;
use std::cell::RefCell;
use std::ffi::c_void;
use std::rc::Rc;

/// Event kinds, in bits 24..26 of an event word (value in bits 16..24, address in bits 0..16).
pub const EVENT_XREAD: u32 = 0;
/// An XDATA write.
pub const EVENT_XWRITE: u32 = 1;
/// A write to a logged SFR (address is the SFR number 0x80..0xFF).
pub const EVENT_SFR: u32 = 2;

/// The model function: serve one `MOVX` access. A read stores the value through `value`; a write finds the stored byte in
/// `*value`. Return 0 for success; anything else stops the run with an error.
pub type Emu8051ModelFn = unsafe extern "C" fn(ctx: *mut c_void, addr: u32, is_write: i32, value: *mut u32) -> i32;

/// What the region, the SFR device and the handle share.
#[derive(Default)]
pub(crate) struct Shared {
    /// Plain XDATA, used when no model is set and for caller pokes.
    pub ram: Option<Ram>,
    /// The caller's model and its context.
    pub model: Option<(Emu8051ModelFn, *mut c_void)>,
    /// Whether events are recorded.
    pub log_on: bool,
    /// Bit `n` set: writes to SFR `0x80 + n` are recorded.
    pub sfr_mask: [u8; 16],
    /// Recorded event words.
    pub events: Vec<u32>,
}

impl Shared {
    /// A fresh state with empty RAM.
    #[must_use]
    pub(crate) fn new() -> Self {
        Self { ram: Some(Ram::new(0x1_0000, 0)), ..Self::default() }
    }

    pub(crate) fn log(&mut self, kind: u32, addr: u16, value: u8) {
        if self.log_on {
            self.events.push(kind << 24 | u32::from(value) << 16 | u32::from(addr));
        }
    }
}

/// The XDATA region of the CPU.
pub(crate) struct ModelRegion(pub Rc<RefCell<Shared>>);

fn model_call(f: Emu8051ModelFn, ctx: *mut c_void, addr: u32, write: bool, value: u32) -> EmuResult<u8> {
    let mut slot = value;
    // SAFETY: `f` and `ctx` were given to `emu8051_set_model`, whose contract is that `f` is callable with `ctx` from this
    // thread until the handle is destroyed and does not unwind; `slot` is a live writable u32 for the call.
    let status = unsafe { f(ctx, addr, i32::from(write), &raw mut slot) };
    if status == 0 {
        Ok(slot as u8)
    } else {
        Err(EmuError::InvalidArgument(format!(
            "8051 model refused the XDATA {} at {addr:#06x}",
            if write { "write" } else { "read" }
        )))
    }
}

impl Region for ModelRegion {
    fn size(&self) -> u32 {
        0x1_0000
    }

    fn read(&mut self, offset: u32, width: Width) -> EmuResult<u32> {
        let mut s = self.0.borrow_mut();
        let v = match s.model {
            Some((f, ctx)) => model_call(f, ctx, offset, false, 0)?,
            None => {
                s.ram.as_mut().ok_or_else(|| EmuError::InvalidArgument("no XDATA".into()))?.read(offset, width)? as u8
            }
        };
        s.log(EVENT_XREAD, offset as u16, v);
        Ok(u32::from(v))
    }

    fn write(&mut self, offset: u32, width: Width, value: u32) -> EmuResult<()> {
        let mut s = self.0.borrow_mut();
        match s.model {
            Some((f, ctx)) => {
                model_call(f, ctx, offset, true, value & 0xFF)?;
            }
            None => s
                .ram
                .as_mut()
                .ok_or_else(|| EmuError::InvalidArgument("no XDATA".into()))?
                .write(offset, width, value)?,
        }
        s.log(EVENT_XWRITE, offset as u16, value as u8);
        Ok(())
    }
}

/// Records writes to the selected SFRs.
pub(crate) struct SfrLog(pub Rc<RefCell<Shared>>);

impl SfrDevice for SfrLog {
    fn write(&mut self, addr: u8, value: u8) {
        let mut s = self.0.borrow_mut();
        if s.sfr_mask[usize::from((addr & 0x7F) >> 3)] >> (addr & 7) & 1 != 0 {
            s.log(EVENT_SFR, u16::from(addr), value);
        }
    }
}
