//! Hooks for the BDMA / CRC engine. The engine itself (copy, CRC-32, withheld ranges) is task D.

use super::{RegisterRule, RuleCtx};
use crate::LatchView;
use emu_core::{Addr, EmuError, EmuResult};

/// Engine start register; bit 0 written as 1 starts a transfer.
pub const BDMA: u32 = 0xA020_1200;
/// Status: never busy, [`DONE`] once something was started.
pub const BDMA_STATUS: u32 = BDMA + 0x04;
/// Mode register (copy 0x4045, CRC 0x0345, DRAM variants 0x4040 and 0x0340).
pub const BDMA_MODE: u32 = BDMA + 0x08;
const RESULT_LOW: u32 = BDMA + 0x30;
const RESULT_HIGH: u32 = BDMA + 0x34;
const DONE: u32 = 0x08;

/// The DMA engine as the register layer sees it. Parameters are read from the latched registers (source at +0x10,
/// destination +0x18, length +0x20, CRC polynomial +0x28 and seed +0x30, each a pair of 16-bit halves).
pub trait BdmaEngine {
    /// A start was written; run the transfer at once (the model has no DMA latency).
    ///
    /// # Errors
    /// `UnknownRegister` for modes or ranges the model does not cover.
    fn start(&mut self, regs: &dyn LatchView, phase: &str) -> EmuResult<()>;
    /// True once a start succeeded.
    fn started(&self) -> bool;
    /// The 32-bit result of the last CRC.
    fn result(&self) -> u32;
}

/// Placeholder engine: refuses to start. Used until the engine is attached.
#[derive(Debug, Default)]
pub struct UnmodelledBdma;

impl BdmaEngine for UnmodelledBdma {
    fn start(&mut self, _regs: &dyn LatchView, _phase: &str) -> EmuResult<()> {
        Err(EmuError::UnknownRegister(Addr::new(BDMA)))
    }

    fn started(&self) -> bool {
        false
    }

    fn result(&self) -> u32 {
        0
    }
}

/// Status and result reads, and the start strobe, around a [`BdmaEngine`].
pub struct BdmaRule {
    engine: Box<dyn BdmaEngine>,
}

impl BdmaRule {
    /// A rule driving `engine`.
    #[must_use]
    pub fn new(engine: Box<dyn BdmaEngine>) -> Self {
        Self { engine }
    }
}

impl RegisterRule for BdmaRule {
    fn name(&self) -> &'static str {
        "bdma"
    }

    fn special(&self) -> Vec<u32> {
        vec![BDMA, BDMA_STATUS, RESULT_LOW, RESULT_HIGH]
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        super::exact(self.special())
    }

    fn read(&mut self, addr: u32, _size: u32, _cx: &RuleCtx<'_>) -> EmuResult<Option<u32>> {
        Ok(match addr {
            BDMA_STATUS => Some(if self.engine.started() { DONE } else { 0 }),
            RESULT_LOW => Some(self.engine.result() & 0xFFFF),
            RESULT_HIGH => Some(self.engine.result() >> 16),
            _ => None,
        })
    }

    fn write(&mut self, addr: u32, _size: u32, value: u32, cx: &RuleCtx<'_>) -> EmuResult<()> {
        if addr == BDMA && value & 1 != 0 {
            self.engine.start(cx.latch, cx.phase)?;
        }
        Ok(())
    }
}
