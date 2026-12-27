//! A stubbed Secure R2: a peer that says it is ready and acknowledges a short,
//! explicit list of requests with a bare interrupt. **No R2 code, cryptography, keys or data**: it never writes a reply,
//! never reads the buffer a request points to, and everything not listed is recorded and left unanswered.
//!
//! This half is the pure part: what was asked, and whether it is on the list. The machine raises the interrupt
//! (`emu-machine`, `stub_r2.rs`). A board turns it on with an `r2-stub` entry in its `devices` list; the addresses, the
//! words and the list are fixed here, so a profile cannot add to them.

use emu_bus::rules::{RegisterRule, RuleCtx, exact};
use emu_core::EmuResult;
use std::cell::RefCell;
use std::rc::Rc;

/// The doorbell registers the application writes (handles 0x100544 and 0x10054c) and the bit that rings each.
pub const DOORBELLS: [(u32, u32); 2] = [(0xA020_0A88, 4), (0xA020_0A98, 2)];

/// The status bytes the ready wait reads, in the order written: `DONE` as a little-endian word at handle 0x103300 and
/// `OK` as a 16-bit word at handle 0x10337a.
pub const READY_BYTES: [(u32, u8); 6] = [
    (0xA020_6600, b'E'),
    (0xA020_6601, b'N'),
    (0xA020_6604, b'O'),
    (0xA020_6605, b'D'),
    (0xA020_66F4, b'K'),
    (0xA020_66F5, b'O'),
];

/// One request the stub acknowledges with a completion interrupt and nothing else.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Acknowledged {
    /// Name used in the record.
    pub name: &'static str,
    /// Command (bits 5:0 of the first mailbox byte).
    pub command: u8,
    /// The 16-bit argument. The pointer differs per build and is not matched or followed.
    pub argument: u16,
}

/// The whole list. A new entry needs a review.
pub const ACKNOWLEDGED: &[Acknowledged] = &[Acknowledged { name: "dough-start-request", command: 1, argument: 0x131 }];

/// The most requests one machine keeps.
pub const MAX_REQUESTS: usize = 64;

/// The header of a request as it stood when the doorbell was rung.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Request {
    /// Command number.
    pub command: u8,
    /// The 16-bit argument.
    pub argument: u16,
    /// The pointer the request carries. Recorded, never followed.
    pub address: u32,
    /// The list entry that acknowledged it; `None`: unanswered.
    pub acknowledged: Option<&'static str>,
    /// Boot phase label at the time.
    pub phase: String,
}

#[derive(Debug, Default)]
struct State {
    requests: Vec<Request>,
    /// Release writes already answered with the ready signal (or to be ignored after a restore).
    served: usize,
    ready: bool,
    acknowledged: bool,
    completion_due: bool,
}

/// The stub's state, shared between the doorbell rule and the machine.
#[derive(Clone, Debug, Default)]
pub struct StubR2(Rc<RefCell<State>>);

impl StubR2 {
    /// The requests recorded so far (at most [`MAX_REQUESTS`]).
    #[must_use]
    pub fn requests(&self) -> Vec<Request> {
        self.0.borrow().requests.clone()
    }

    /// Whether the ready signal has been given since the last reset.
    #[must_use]
    pub fn ready(&self) -> bool {
        self.0.borrow().ready
    }

    /// Whether `releases` release writes include one not yet answered.
    #[must_use]
    pub fn ready_due(&self, releases: usize) -> bool {
        releases > self.0.borrow().served
    }

    /// The machine gave the ready signal for the first `releases` release writes.
    pub fn set_ready(&self, releases: usize) {
        let mut s = self.0.borrow_mut();
        (s.served, s.ready, s.acknowledged, s.completion_due) = (releases, true, false, false);
    }

    /// Whether a completion interrupt is owed; asking clears it.
    #[must_use]
    pub fn take_completion(&self) -> bool {
        std::mem::take(&mut self.0.borrow_mut().completion_due)
    }

    /// After a snapshot restore: nothing is owed, and only a later release write starts the stub again.
    pub fn reset(&self, releases: usize) {
        *self.0.borrow_mut() = State { served: releases, ..State::default() };
    }

    /// The register rule that watches the doorbells.
    #[must_use]
    pub fn rule(&self) -> Box<dyn RegisterRule> {
        Box::new(Doorbell(self.clone()))
    }
}

struct Doorbell(StubR2);

impl RegisterRule for Doorbell {
    fn name(&self) -> &'static str {
        "stub-r2"
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        exact(DOORBELLS.map(|(a, _)| a))
    }

    fn write(&mut self, addr: u32, _size: u32, value: u32, cx: &RuleCtx<'_>) -> EmuResult<()> {
        if !DOORBELLS.iter().any(|&(a, bit)| a == addr && value & bit != 0) {
            return Ok(());
        }
        // Handles 0x103300..0x103308: command, state, argument (16 bit), pointer (32 bit, as two 16-bit registers).
        let header = cx.latch.latched(0xA020_6600, 2);
        let (first, state) = (header & 0xFF, (header >> 8) & 0xFF);
        let argument = cx.latch.latched(0xA020_6604, 2) as u16;
        let address = (cx.latch.latched(0xA020_6608, 2) & 0xFFFF) | (cx.latch.latched(0xA020_660C, 2) << 16);
        let command = (first & 0x3F) as u8;
        let mut s = self.0.0.borrow_mut();
        // Port active (bit 7) and state 2 (waiting) make it a request; the list is answered once per ready signal.
        let listed = ACKNOWLEDGED.iter().find(|a| a.command == command && a.argument == argument);
        let acknowledged =
            listed.filter(|_| s.ready && !s.acknowledged && first & 0x80 != 0 && state & 7 == 2).map(|a| a.name);
        if acknowledged.is_some() {
            (s.acknowledged, s.completion_due) = (true, true);
        }
        if s.requests.len() < MAX_REQUESTS {
            s.requests.push(Request { command, argument, address, acknowledged, phase: cx.phase.to_owned() });
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::indexing_slicing)]
    use super::*;
    use emu_bus::LatchView;

    /// The mailbox header as bytes.
    struct Header([(u32, u8); 8]);

    impl LatchView for Header {
        fn latched(&self, addr: u32, size: u32) -> u32 {
            let byte = |a| self.0.iter().find(|(k, _)| *k == a).map_or(0, |(_, v)| u32::from(*v));
            (0..size).fold(0, |v, i| v | byte(addr + i) << (8 * i))
        }

        fn subbank(&self) -> u8 {
            0
        }
    }

    fn ring(stub: &StubR2, command: u8, argument: u16) {
        let [low, high] = argument.to_le_bytes();
        let latch = Header([
            (0xA020_6600, 0x80 | command),
            (0xA020_6601, 0x42),
            (0xA020_6604, low),
            (0xA020_6605, high),
            (0xA020_6608, 0x89),
            (0xA020_6609, 0x42),
            (0xA020_660C, 0x45),
            (0xA020_660D, 0),
        ]);
        let cx = RuleCtx { latch: &latch, phase: "app" };
        let mut rule = stub.rule();
        rule.write(DOORBELLS[0].0, 1, 0, &cx).unwrap();
        rule.write(DOORBELLS[0].0, 1, 4, &cx).unwrap();
    }

    #[test]
    fn only_the_listed_request_is_acknowledged_and_only_once_after_ready() {
        let stub = StubR2::default();
        ring(&stub, 1, 0x131);
        assert!(!stub.take_completion(), "not before the ready signal");
        stub.set_ready(1);
        ring(&stub, 2, 0x131);
        ring(&stub, 1, 0x130);
        assert!(!stub.take_completion(), "another command or argument is not on the list");
        ring(&stub, 1, 0x131);
        assert!(stub.take_completion());
        assert!(!stub.take_completion());
        ring(&stub, 1, 0x131);
        assert!(!stub.take_completion(), "a repeat is left unanswered");
        let got = stub.requests();
        assert_eq!(got.len(), 5, "a write of 0 is not a ring");
        assert_eq!(got.iter().filter(|r| r.acknowledged.is_some()).count(), 1);
        assert_eq!((got[3].argument, got[3].address), (0x131, 0x0045_4289));
        assert_eq!(got[3].acknowledged, Some("dough-start-request"));
    }

    #[test]
    fn a_reset_waits_for_a_new_release() {
        let stub = StubR2::default();
        assert!(stub.ready_due(1));
        stub.set_ready(1);
        assert!(!stub.ready_due(1) && stub.ready());
        stub.reset(3);
        assert!(!stub.ready_due(3) && !stub.ready() && stub.ready_due(4));
        assert!(stub.requests().is_empty());
    }
}
