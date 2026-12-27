//! The Secure R2 release register `0xa0201d00` as a logged write.
//!
//! The write is accepted and recorded. Nothing runs behind it, nothing is released and nothing replies: reads and the
//! latch are exactly those of a plain register, so state and digests are unchanged. Whether the access is allowed at
//! all is still the register table's decision (the rule needs a row like any other register). A board profile turns the
//! log on with a `release-log` entry in its `devices` list; the address is fixed here, a profile cannot move it.

use emu_bus::rules::{RegisterRule, RuleCtx, exact};
use emu_core::EmuResult;
use std::cell::RefCell;
use std::rc::Rc;

/// Byte address of the release register (RIU handle 0x100e80).
pub const RELEASE: u32 = 0xA020_1D00;

/// The most writes one machine keeps.
pub const MAX_WRITES: usize = 64;

/// One write of the release register.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ReleaseWrite {
    /// The value written.
    pub value: u32,
    /// Width in bytes.
    pub size: u8,
    /// Boot phase label at the time.
    pub phase: String,
    /// pc of the block that wrote (`None`: the host wrote it, or the run was stepped by instruction).
    pub pc: Option<u32>,
    /// `icount` at the start of that block.
    pub icount: Option<u64>,
}

impl std::fmt::Display for ReleaseWrite {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "Secure R2 release register {RELEASE:#010x} <- {:#x} ({} bytes, {}",
            self.value, self.size, self.phase
        )?;
        if let (Some(pc), Some(icount)) = (self.pc, self.icount) {
            write!(f, ", block pc {pc:#x}, instruction {icount}")?;
        }
        f.write_str("): logged only, nothing is released or replies")
    }
}

/// The record shared between the register rule and the machine.
#[derive(Clone, Debug, Default)]
pub struct ReleaseLog(Rc<RefCell<Vec<ReleaseWrite>>>);

impl ReleaseLog {
    /// The writes recorded so far (at most [`MAX_WRITES`]).
    #[must_use]
    pub fn writes(&self) -> Vec<ReleaseWrite> {
        self.0.borrow().clone()
    }

    /// How many writes are recorded.
    #[must_use]
    pub fn len(&self) -> usize {
        self.0.borrow().len()
    }

    /// True if nothing was written.
    #[must_use]
    pub fn is_empty(&self) -> bool {
        self.0.borrow().is_empty()
    }

    /// Names the block that made the writes from index `from` on, and returns them.
    #[must_use]
    pub fn attribute(&self, from: usize, pc: u32, icount: u64) -> Vec<ReleaseWrite> {
        let mut writes = self.0.borrow_mut();
        writes
            .iter_mut()
            .skip(from)
            .map(|w| {
                (w.pc, w.icount) = (Some(pc), Some(icount));
                w.clone()
            })
            .collect()
    }

    /// The register rule that feeds this record.
    #[must_use]
    pub fn rule(&self) -> Box<dyn RegisterRule> {
        Box::new(Release(self.clone()))
    }
}

struct Release(ReleaseLog);

impl RegisterRule for Release {
    fn name(&self) -> &'static str {
        "release-log"
    }

    fn claims(&self) -> Option<Vec<(u32, u32)>> {
        exact(vec![RELEASE])
    }

    fn write(&mut self, addr: u32, size: u32, value: u32, cx: &RuleCtx<'_>) -> EmuResult<()> {
        let mut writes = self.0.0.borrow_mut();
        if addr == RELEASE && writes.len() < MAX_WRITES {
            let size = u8::try_from(size).unwrap_or(u8::MAX);
            writes.push(ReleaseWrite { value, size, phase: cx.phase.to_owned(), pc: None, icount: None });
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::indexing_slicing)]
    use super::*;
    use emu_bus::XcLatch;

    #[test]
    fn a_write_is_recorded_and_nothing_answers() {
        let log = ReleaseLog::default();
        let mut rule = log.rule();
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "app" };
        assert!(rule.special().is_empty(), "the table still decides whether the access is allowed");
        rule.write(RELEASE + 1, 1, 7, &cx).unwrap();
        assert!(log.is_empty());
        rule.write(RELEASE, 1, 7, &cx).unwrap();
        assert_eq!(rule.read(RELEASE, 1, &cx).unwrap(), None);
        assert_eq!(rule.clear_mask(RELEASE, 1, &cx), 0);
        let named = log.attribute(0, 0x1234, 9);
        assert_eq!(named, log.writes());
        assert_eq!((named[0].value, named[0].pc, named[0].icount), (7, Some(0x1234), Some(9)));
        assert!(named[0].to_string().contains("logged only"));
    }

    #[test]
    fn the_record_is_bounded() {
        let log = ReleaseLog::default();
        let mut rule = log.rule();
        let latch = XcLatch::new();
        let cx = RuleCtx { latch: &latch, phase: "app" };
        for _ in 0..MAX_WRITES + 3 {
            rule.write(RELEASE, 1, 1, &cx).unwrap();
        }
        assert_eq!(log.len(), MAX_WRITES);
    }
}
