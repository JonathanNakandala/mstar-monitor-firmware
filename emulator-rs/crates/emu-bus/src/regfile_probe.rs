//! What stands behind an address of the register file, for reports (the trust report). Looks only; changes nothing.

use crate::rules::RuleCtx;
use crate::table::Kind;
use crate::{LatchView, RegisterFile};

/// The facts about one access of `size` bytes at `addr`.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct RegProbe {
    /// The label of the port that owns the address, if one does (it then answers, before table, latch and rules).
    pub port: Option<&'static str>,
    /// How many of the bytes were written (by anyone) in the current XC sub-bank.
    pub written: u32,
    /// The latched value (never-written bytes read 0).
    pub latched: u32,
    /// Bits the self-clearing rules remove from the latched value on a read.
    pub clear_mask: u32,
    /// Some byte is held by the input-signal overlay (signal rows and level events).
    pub overlay: bool,
    /// Names of the rules whose bounded claims cover the address.
    pub claimants: Vec<&'static str>,
    /// Names of the rules that do not say what they claim (they may react to anything).
    pub unbounded: Vec<&'static str>,
    /// The strict-table row, as `access=.. phase=.. assumed_zero=..`.
    pub row: Option<String>,
    /// The documented range that allows the address, with its evidence tag.
    pub documented: Option<(String, char)>,
    /// The selected XC sub-bank.
    pub subbank: u8,
}

impl RegisterFile {
    /// Tells the poll guard that the tick handler starts or ends ([`crate::rules::PollGuard::set_in_tick`]).
    pub fn set_in_tick(&mut self, in_tick: bool) {
        self.polls.set_in_tick(in_tick);
    }

    /// Describes what a read or write of `size` bytes at `addr` meets. Without `full` the rule names, the table row and
    /// the documented range are left out (they cost allocations).
    #[must_use]
    pub fn probe(&self, addr: u32, size: u32, kind: Kind, full: bool) -> RegProbe {
        let subbank = self.latch.subbank();
        let mut p = RegProbe {
            port: self.ports.iter().find(|p| p.owns(addr)).map(|p| p.label()),
            written: (0..size).filter(|i| self.latch.contains(addr.wrapping_add(*i))).count() as u32,
            latched: self.latch.latched(addr, size),
            overlay: (0..size).any(|i| self.signal.contains_key(&addr.wrapping_add(i))),
            subbank,
            ..RegProbe::default()
        };
        let cx = RuleCtx { latch: &self.latch, phase: &self.phase };
        p.clear_mask = self.rules.iter().fold(0, |m, r| m | r.clear_mask(addr, size, &cx));
        if !full {
            return p;
        }
        for rule in &self.rules {
            match rule.claims() {
                None => p.unbounded.push(rule.name()),
                Some(c) if c.iter().any(|(lo, hi)| (*lo..=*hi).contains(&addr)) => p.claimants.push(rule.name()),
                Some(_) => {}
            }
        }
        let table = self.strict.table();
        p.row = table.get(addr).map(|e| {
            let access = match (e.access.allows(Kind::Read), e.access.allows(Kind::Write)) {
                (true, true) => "rw",
                (true, false) => "r",
                _ => "w",
            };
            format!("access={access} phase={} assumed_zero={}", e.phase, e.assumed_zero)
        });
        p.documented = table.docs.iter().find(|d| d.allows(addr, kind, subbank)).map(|d| {
            let sub = d.subbank.map_or_else(String::new, |s| format!(" sub-bank {s:#x}"));
            (format!("{:#010x}..={:#010x}{sub}", d.first, d.last), d.tag)
        });
        p
    }
}
