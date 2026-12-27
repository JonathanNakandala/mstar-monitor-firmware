//! A baud change while a receive frame is on the line: the frame keeps the bit time it started with.
//!
//! The receive side evaluates a frame's length from the registers at poll time, so a rewrite of the UART 1 reload
//! (`S1RELL` 0x9D, `S1RELH` 0xBB) or of `S1CON` mid-frame would stretch or shrink a frame that had already started.
//! The PM firmware rewrites the reload at run time, so the frame in flight is re-anchored here: its start is
//! moved so that, under the new registers, it still ends when it would have ended under the old ones. The transmit
//! side needs nothing: it costs a frame with the registers in force when `SBUF` is written. The reload formula
//! itself is the established one (`fosc/(32*(1024-reload))`, see `serial_timing`); a reload half still at its reset value 0 is not a rate in flight; `PCON.SMOD` on UART 1 has no
//! evidence in the repo and is not applied.

use crate::serial::{Port, Serial};
use crate::serial_timing::frame;

const REN: u8 = 0x10;
const RI: u8 = 0x01;
const S1RELL: u8 = 0x9D;
const S1RELH: u8 = 0xBB;

impl Serial {
    /// Whether `addr` is a UART 1 baud reload register of the modelled UART 1.
    pub(crate) fn is_baud_reg(&self, addr: u8) -> bool {
        self.state.config.uart1 && matches!(addr, S1RELL | S1RELH)
    }

    /// A write of `v` to the baud-related register `addr` of `port`, before the SFR file stores it.
    pub(crate) fn rebaud(&mut self, port: Port, addr: u8, v: u8, now: u64, sfr: &mut [u8; 128]) {
        self.poll(now, sfr);
        // A half of the reload still at its reset value 0 is being programmed for the first time (the reload is
        // written in two steps): no frame can have started at that half-written rate.
        if sfr[usize::from(addr & 0x7F)] == 0 {
            return;
        }
        let mut after = *sfr;
        after[usize::from(addr & 0x7F)] = v;
        self.reanchor(port, now, sfr, &after);
    }

    /// Keeps the end of the receive frame in flight on `port` when the registers change from `old` to `new`.
    pub(crate) fn reanchor(&mut self, port: Port, now: u64, old: &[u8; 128], new: &[u8; 128]) {
        let c = match port {
            Port::Uart0 => 0x98,
            Port::Uart1 => 0x9B,
        } & 0x7F;
        let per = u64::from(self.state.config.clocks_per_instruction);
        let ch = self.chan(port);
        if old[c] & (REN | RI) != REN {
            return;
        }
        let Some(front) = ch.rx.front().copied() else { return };
        let start = front.not_before.max(ch.rx_last).max(ch.ren_since);
        let (ri_old, ri_new) = (frame(port, old).ri(per), frame(port, new).ri(per));
        if start > now || ri_old == ri_new {
            return;
        }
        let anchor = (start + ri_old).saturating_sub(ri_new);
        if let Some(f) = ch.rx.front_mut() {
            f.not_before = anchor;
        }
        ch.rx_last = ch.rx_last.min(anchor);
        ch.ren_since = ch.ren_since.min(anchor);
    }
}
