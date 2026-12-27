//! An opt-in log of the program's `MOVX` accesses: per XDATA address the number of reads and writes and where the
//! first one came from. Addresses and program counters only; no code or data bytes are kept.

use crate::Cpu8051;
use std::cell::RefCell;
use std::collections::BTreeMap;
use std::rc::Rc;

/// What was seen at one XDATA address.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct XdataUse {
    /// Loads.
    pub reads: u64,
    /// Stores.
    pub writes: u64,
    /// Code bank of the first access.
    pub bank: usize,
    /// Program counter after the instruction that made the first access.
    pub next_pc: u16,
}

/// A shared handle to the log, so that it outlives a CPU that is reset.
#[derive(Clone, Debug, Default)]
pub struct AccessLog(Rc<RefCell<BTreeMap<u16, XdataUse>>>);

impl AccessLog {
    pub(crate) fn note(&self, addr: u16, write: bool, bank: usize, next_pc: u16) {
        let mut log = self.0.borrow_mut();
        let entry = log.entry(addr).or_insert(XdataUse { bank, next_pc, ..XdataUse::default() });
        if write {
            entry.writes += 1;
        } else {
            entry.reads += 1;
        }
    }

    /// A copy of what has been seen, by address.
    #[must_use]
    pub fn entries(&self) -> BTreeMap<u16, XdataUse> {
        self.0.borrow().clone()
    }

    /// The log as JSON: `{"xdata":{"0x0442":{"reads":..,"writes":..,"bank":..,"next_pc":..}}}`.
    #[must_use]
    pub fn to_json(&self) -> String {
        let rows: Vec<String> = self
            .0
            .borrow()
            .iter()
            .map(|(a, u)| {
                let XdataUse { reads, writes, bank, next_pc } = u;
                format!(r#""{a:#06x}":{{"reads":{reads},"writes":{writes},"bank":{bank},"next_pc":{next_pc}}}"#)
            })
            .collect();
        format!(r#"{{"xdata":{{{}}}}}"#, rows.join(","))
    }
}

impl Cpu8051 {
    /// Counts every `MOVX` access into `log`.
    pub fn set_access_log(&mut self, log: AccessLog) {
        self.access = Some(log);
    }

    pub(crate) fn note_access(&self, addr: u16, write: bool) {
        if let Some(log) = &self.access {
            log.note(addr, write, self.code.active(), self.pc);
        }
    }
}
