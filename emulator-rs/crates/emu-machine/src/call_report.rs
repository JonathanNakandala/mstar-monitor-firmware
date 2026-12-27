//! `Machine::call_observed` (rung 7S): call a stock function in the booted machine and record what the call left
//! behind: every register before and after, the stores made to the stack window around the entry r1, the register-space
//! (MMIO) accesses, the instructions executed and how the call ended. Nothing here judges the call; the rung 7S writer
//! (`rung-evidence`, `rung7s`) applies the rules. The call is deterministic: the machine's tick delivery is off inside
//! [`Machine::call`], and the observers only look.

use crate::{Machine, WATCH_WRITE, WatchAction};
use emu_core::{EmuError, EmuResult};

/// How the call ended.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CallEnd {
    /// The pc reached [`Machine::CALL_RETURN`].
    Returned,
    /// The pc reached one of the extra stops.
    Stopped(u32),
    /// The instruction budget was used up (`Stuck`).
    Timeout,
    /// The core or a device raised an error (the class and text, for example `BusError`).
    Fault(String),
}

impl CallEnd {
    /// A short, stable name: `returned`, `stopped`, `timeout` or `fault`.
    #[must_use]
    pub fn name(&self) -> &'static str {
        match self {
            Self::Returned => "returned",
            Self::Stopped(_) => "stopped",
            Self::Timeout => "timeout",
            Self::Fault(_) => "fault",
        }
    }
}

/// One store seen while the call ran.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct StackStore {
    /// Byte address.
    pub addr: u32,
    /// Width in bytes.
    pub size: u8,
    /// Value stored.
    pub value: u32,
    /// pc at the start of the block holding the store.
    pub pc: u32,
}

/// What to observe.
#[derive(Clone, Copy, Debug)]
pub struct CallOptions {
    /// Instruction budget of the call.
    pub limit: u64,
    /// Bytes below the entry r1 whose stores are recorded (the callee's frame and what it calls).
    pub below: u32,
    /// Bytes from the entry r1 upwards whose stores are recorded (the caller's frame).
    pub above: u32,
}

impl Default for CallOptions {
    fn default() -> Self {
        Self { limit: 3_000_000, below: 0x4000, above: 0x100 }
    }
}

/// The result of [`Machine::call_observed`].
#[derive(Clone, Debug)]
pub struct CallObservation {
    /// Registers r0..r31 at the entry (arguments set).
    pub before: [u32; 32],
    /// Registers r0..r31 when the call ended.
    pub after: [u32; 32],
    /// The pc the call ended at.
    pub pc: u32,
    /// How it ended.
    pub end: CallEnd,
    /// Instructions executed by the call.
    pub instructions: u64,
    /// Stores in `[r1 - below, r1)`: the callee's own frame (and deeper frames).
    pub frame_stores: Vec<StackStore>,
    /// Stores in `[r1, r1 + above)`: the caller's frame.
    pub caller_stores: Vec<StackStore>,
    /// Register-space loads during the call.
    pub mmio_reads: u64,
    /// Register-space stores during the call.
    pub mmio_writes: u64,
}

impl CallObservation {
    /// r11, the register `emu call` has always printed as the result (many stock functions answer in r3 instead; the 7S writer records both).
    #[must_use]
    pub fn result(&self) -> u32 {
        self.after[11]
    }
}

fn store(h: &crate::WatchHit) -> StackStore {
    StackStore { addr: h.addr, size: h.size, value: h.value.unwrap_or(0), pc: h.pc }
}

impl Machine {
    /// As [`Machine::call`], observed (see the module docs). A timeout or a fault is reported in the observation, not as
    /// an error, so the caller still has the registers and stores up to that point. The register log and the watches
    /// the call needs are installed and removed again; the register log is switched off again unless it already held counts (then it keeps them, plus the call's).
    ///
    /// # Errors
    /// `InvalidArgument` for too many arguments or a stack window outside the address space.
    pub fn call_observed(
        &mut self,
        addr: u32,
        args: &[u32],
        stops: &[u32],
        opts: &CallOptions,
    ) -> EmuResult<CallObservation> {
        if args.len() > Self::CALL_MAX_ARGS {
            return Err(EmuError::InvalidArgument(format!(
                "{} arguments, at most {}",
                args.len(),
                Self::CALL_MAX_ARGS
            )));
        }
        let mut before = self.cpu.r;
        for (slot, value) in before.iter_mut().skip(3).zip(args) {
            *slot = *value;
        }
        before[9] = Self::CALL_RETURN;
        let sp = self.cpu.r[1];
        let low = sp.saturating_sub(opts.below);
        let (below_len, above_len) = (sp - low, opts.above.min(u32::MAX - sp));
        let ids = [(low, below_len), (sp, above_len)]
            .into_iter()
            .filter(|(_, len)| *len > 0)
            .map(|(start, len)| self.add_watch(start, len, WATCH_WRITE, WatchAction::Log))
            .collect::<EmuResult<Vec<u32>>>()?;
        let log_before = self.register_log();
        self.set_register_log(true);
        self.clear_watch_hits();
        let start = self.cpu.icount;
        let result = self.call(addr, args, stops, opts.limit);
        let instructions = self.cpu.icount - start;
        let (mut mmio_reads, mut mmio_writes) = (0, 0);
        for (a, u) in self.register_log() {
            let old = log_before.get(&a).copied().unwrap_or_default();
            mmio_reads += u.reads - old.reads;
            mmio_writes += u.writes - old.writes;
        }
        if log_before.is_empty() {
            self.set_register_log(false);
        }
        let (mut frame_stores, mut caller_stores) = (Vec::new(), Vec::new());
        for h in self.watch_hits().iter().filter(|h| h.write) {
            if h.addr < sp { &mut frame_stores } else { &mut caller_stores }.push(store(h));
        }
        for id in ids {
            self.remove_watch(id);
        }
        let (pc, end) = match result {
            Ok(pc) if pc == Self::CALL_RETURN => (pc, CallEnd::Returned),
            Ok(pc) => (pc, CallEnd::Stopped(pc)),
            Err(EmuError::Stuck(_)) => (self.cpu.pc, CallEnd::Timeout),
            Err(e) => (self.cpu.pc, CallEnd::Fault(format!("{e:?}"))),
        };
        Ok(CallObservation {
            before,
            after: self.cpu.r,
            pc,
            end,
            instructions,
            frame_stores,
            caller_stores,
            mmio_reads,
            mmio_writes,
        })
    }
}
