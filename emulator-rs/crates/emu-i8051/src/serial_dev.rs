//! The register side of the serial model: what a read or write of `SCON`, `SBUF`, `S1CON`, `S1BUF` does, and the
//! lazy update of `TI`/`RI`.

use crate::serial::{Port, RxByte, Serial, TxRecord};
use crate::serial_timing::{S1BUF, S1CON, SBUF, SCON, frame};

const TI: u8 = 0x02;
const RI: u8 = 0x01;
const REN: u8 = 0x10;
const SM2: u8 = 0x20;
const TB8: u8 = 0x08;
const RB8: u8 = 0x04;

fn ctl(port: Port) -> usize {
    usize::from(
        match port {
            Port::Uart0 => SCON,
            Port::Uart1 => S1CON,
        } & 0x7F,
    )
}

impl Serial {
    /// The port and whether it is the data register for an SFR address, if the address is a modelled one.
    pub(crate) fn decode(&self, addr: u8) -> Option<(Port, bool)> {
        match addr {
            SCON => Some((Port::Uart0, false)),
            SBUF => Some((Port::Uart0, true)),
            S1CON if self.state.config.uart1 => Some((Port::Uart1, false)),
            S1BUF if self.state.config.uart1 => Some((Port::Uart1, true)),
            _ => None,
        }
    }

    fn per(&self) -> u64 {
        u64::from(self.state.config.clocks_per_instruction)
    }

    /// Brings `TI` and `RI` of every port up to date at instruction count `now`.
    pub(crate) fn poll(&mut self, now: u64, sfr: &mut [u8; 128]) {
        for port in [Port::Uart0, Port::Uart1] {
            if port == Port::Uart1 && !self.state.config.uart1 {
                continue;
            }
            self.poll_port(port, now, sfr);
        }
    }

    fn poll_port(&mut self, port: Port, now: u64, sfr: &mut [u8; 128]) {
        let (c, per) = (ctl(port), self.per());
        let ch = self.chan(port);
        if ch.ti_at.is_some_and(|t| t <= now) {
            ch.ti_at = None;
            sfr[c] |= TI;
        }
        while sfr[c] & (REN | RI) == REN {
            let Some(front) = ch.rx.front().copied() else { break };
            let f = frame(port, sfr);
            let done = front.not_before.max(ch.rx_last).max(ch.ren_since) + f.ri(per);
            if done > now {
                break;
            }
            ch.rx.pop_front();
            ch.rx_last = done;
            let nine = f.bits == 11;
            if nine && sfr[c] & SM2 != 0 && !front.ninth {
                continue;
            }
            ch.rx_reg = front.byte;
            sfr[c] |= RI;
            if nine || !f.sync {
                let rb8 = if nine { front.ninth } else { true };
                sfr[c] = sfr[c] & !RB8 | if rb8 { RB8 } else { 0 };
            }
        }
    }

    /// A read of a modelled register: the receive buffer for `SBUF`, the (just updated) control byte otherwise.
    pub(crate) fn read(&mut self, port: Port, data: bool, now: u64, sfr: &mut [u8; 128]) -> u8 {
        self.poll(now, sfr);
        if data { self.chan(port).rx_reg } else { sfr[ctl(port)] }
    }

    /// A write of a modelled register, before the SFR file stores it.
    pub(crate) fn write(&mut self, port: Port, data: bool, v: u8, now: u64, sfr: &mut [u8; 128]) {
        self.poll(now, sfr);
        let (c, per) = (ctl(port), self.per());
        if !data {
            if port == Port::Uart1 {
                let mut after = *sfr;
                after[c] = v;
                self.reanchor(port, now, sfr, &after);
            }
            if v & REN != 0 && sfr[c] & REN == 0 {
                let drop = self.state.config.drop_rx_on_ren;
                let ch = self.chan(port);
                ch.ren_since = now;
                if drop {
                    ch.rx.clear();
                }
            }
            return;
        }
        let f = frame(port, sfr);
        let ninth = sfr[c] & TB8 != 0;
        let ch = self.chan(port);
        let start = now.max(ch.tx_free);
        let rec = TxRecord { port, byte: v, ninth, start, done: start + f.ti(per) };
        ch.tx_free = start + f.busy(per);
        ch.ti_at = Some(rec.done);
        ch.tx.push(rec);
        let after = ch.tx_free;
        if let Some(peer) = self.peer.as_mut() {
            let answer = peer.on_tx(&rec);
            let ch = self.chan(port);
            ch.rx.extend(answer.into_iter().map(|byte| RxByte { byte, ninth: false, not_before: after }));
        }
    }
}
