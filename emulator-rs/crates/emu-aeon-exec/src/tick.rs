//! The tick-timer interrupt (vector 5) at the executor level (grade [I]: vendor simulator, silicon unconfirmed).
//!
//! What is modelled is the delivery rule, not the timer's clock: the simulator's TTCR counts simulated time (not
//! instructions, and not the same between runs), so the expiry is an input: [`Cpu::raise_tick`]. Everything after the
//! expiry was observed in the simulator on programs of ours:
//!
//! * expiry with TTMR[IE] (bit 29) set sets TTMR[IP] (bit 28) and leaves a pending tick; with IE clear nothing happens;
//! * a pending tick is taken before the next instruction whenever SR[TEE] (bit 1) is set, so right after `bt.ei`, an
//!   `mtspr` of SR with bit 1, and `rfe`; SR[IEE] (bit 2) alone does not gate it; there is no one-instruction delay;
//! * entry: EPCR is the instruction not yet run, ESR the SR (F and CY in bits 9 and 10), EEAR untouched, SR loses TEE and
//!   IEE, the handler is at vector 5; no nesting (TEE is clear inside), and the entry is not an instruction (`icount`);
//! * entry does not clear the pending tick: after `rfe` restores TEE it is taken again at once, until a TTMR write
//!   clears it;
//! * the simulator does not keep a software-written IP: a write of 0x90000014 reads back 0x80000014. Rust stores the
//!   value as written (the reference emulator does too, `insn_differential` pins it): a known difference;
//! * a TTMR write drops a pending tick unless it writes mode 0 with IE set (seven writes seen; the rule is a fit, not
//!   an explanation). Writes that re-arm the timer expire again by simulated time, which is not modelled.
//!
//! Not modelled: counting (TTCR is a plain value), the period, the modes, and external interrupts (PICMR and PICSR
//! are plain values in the simulator as well: no vector 8 entry was seen with any mask or status).

use crate::Cpu;
use crate::spr::SR;
use crate::traps::{TICK, TrapConfig, take};

/// The tick timer mode register.
pub const TTMR: u16 = 0x5000;
/// TTMR bit 29: interrupt enable.
pub const TTMR_IE: u32 = 1 << 29;
/// TTMR bit 28: interrupt pending.
pub const TTMR_IP: u32 = 1 << 28;
/// SR bit 1: tick exception enable.
pub const SR_TEE: u32 = 1 << 1;

impl Cpu {
    /// The timer expires: with TTMR[IE] set, TTMR[IP] is set and a tick is pending; otherwise nothing changes.
    pub fn raise_tick(&mut self) {
        let ttmr = self.sprs.get(TTMR);
        if ttmr & TTMR_IE != 0 {
            self.sprs.set(TTMR, ttmr | TTMR_IP);
            self.tick_pending = true;
        }
    }

    /// Whether a tick is pending (not yet cleared by a TTMR write).
    #[must_use]
    pub fn tick_pending(&self) -> bool {
        self.tick_pending
    }

    /// An `mtspr` of TTMR: a pending tick is dropped unless the write is mode 0 with IE set.
    pub(crate) fn ttmr_written(&mut self, value: u32) {
        if !(value >> 30 == 0 && value & TTMR_IE != 0) {
            self.tick_pending = false;
        }
    }

    /// Enters the tick exception if one is pending and SR[TEE] is set; `next` is the instruction that runs next (EPCR).
    /// Returns the handler address.
    pub(crate) fn deliver_tick(&mut self, next: u32) -> Option<u32> {
        if !self.tick_pending || self.sprs.get(SR) & SR_TEE == 0 {
            return None;
        }
        let mirror = self.sr();
        let (at, saved) = take(&mut self.sprs, TrapConfig::default(), TICK, next, 0, None, mirror);
        self.exceptions.push((TICK, saved));
        Some(at)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::spr::{EEAR, EPCR, ESR};

    #[test]
    fn expiry_needs_ie_and_sets_ip() {
        let mut c = Cpu::new();
        c.raise_tick();
        assert!(!c.tick_pending());
        c.sprs.set(TTMR, 0xA000_0014);
        c.raise_tick();
        assert_eq!((c.tick_pending(), c.sprs.get(TTMR)), (true, 0xB000_0014));
    }

    #[test]
    fn delivery_follows_tee_only_and_saves_the_next_instruction() {
        let mut c = Cpu::new();
        c.sprs.set(TTMR, TTMR_IE);
        c.raise_tick();
        c.sprs.set(SR, 0x8005);
        assert_eq!(c.deliver_tick(0x1000), None, "IEE alone does not gate");
        c.sprs.set(SR, 0x8003);
        assert_eq!(c.deliver_tick(0x1000), Some(0x20_0500));
        assert_eq!((c.sprs.get(EPCR), c.sprs.get(ESR), c.sprs.get(SR), c.sprs.get(EEAR)), (0x1000, 0x8003, 0x8001, 0));
        assert_eq!(c.exceptions, [(TICK, 0x1000)]);
        assert_eq!(c.deliver_tick(0x2000), None, "TEE is clear inside the handler");
        assert!(c.tick_pending(), "entry does not clear the pending tick");
    }

    #[test]
    fn ttmr_write_drops_the_pending_tick_unless_mode_zero_with_ie() {
        for (value, kept) in
            [(0, false), (0x2000_0000, true), (0x3000_0000, true), (0x8000_0014, false), (0xA000_0014, false)]
        {
            let mut c = Cpu::new();
            c.tick_pending = true;
            c.ttmr_written(value);
            assert_eq!(c.tick_pending(), kept, "{value:#x}");
        }
    }
}
