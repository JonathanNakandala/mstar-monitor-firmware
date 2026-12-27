//! The register file's fast path: bit sets in front of the ordered records (see [`RegisterFile`]).

use crate::{RegBits, RegisterFile};

impl RegisterFile {
    /// Rebuilds the bit sets of special and rule-claimed addresses from the rules.
    pub(crate) fn index_rules(&mut self) {
        self.special_bits.reset();
        self.ruled.reset();
        self.any_rule_unbounded = false;
        for a in &self.special {
            if let Some(i) = RegBits::index(*a) {
                self.special_bits.set(i);
            }
        }
        for rule in &self.rules {
            let Some(claims) = rule.claims() else {
                self.any_rule_unbounded = true;
                continue;
            };
            for (first, last) in claims {
                for a in first..=last {
                    if let Some(i) = RegBits::index(a) {
                        self.ruled.set(i);
                    }
                }
            }
        }
    }

    #[inline]
    pub(crate) fn is_special(&self, addr: u32) -> bool {
        match RegBits::index(addr) {
            Some(i) => self.special_bits.get(i),
            None => self.special.contains(&addr),
        }
    }

    /// True if no rule can react to an access starting at `addr`: it is a plain latch.
    #[inline]
    pub(crate) fn is_plain(&self, addr: u32) -> bool {
        !self.any_rule_unbounded && RegBits::index(addr).is_some_and(|i| !self.ruled.get(i))
    }

    pub(crate) fn note_read_before_write(&mut self, addr: u32) {
        match RegBits::index(addr) {
            Some(i) if self.rbw_bits.get(i) => {}
            Some(i) => {
                self.rbw_bits.set(i);
                self.read_before_write.insert(addr);
            }
            None => {
                self.read_before_write.insert(addr);
            }
        }
    }
}
