//! General-purpose register and special-purpose register numbers.

use crate::{EmuError, EmuResult};

/// A general-purpose register index, 0..=31 (checked on construction).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Reg(u8);

impl Reg {
    /// Number of general-purpose registers.
    pub const COUNT: usize = 32;

    /// Checked constructor.
    ///
    /// # Errors
    /// [`EmuError::BadRegister`] if `n` is 32 or more.
    pub const fn new(n: u8) -> EmuResult<Self> {
        if (n as usize) < Self::COUNT { Ok(Self(n)) } else { Err(EmuError::BadRegister(n)) }
    }

    /// The register as an array index.
    #[must_use]
    pub const fn index(self) -> usize {
        self.0 as usize
    }
}

/// A special-purpose register number.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Spr(pub u16);

impl Spr {
    /// Supervision register.
    pub const SR: Spr = Spr(0x0011);
    /// Exception program counter.
    pub const EPCR: Spr = Spr(0x0020);
    /// Exception effective address (vendor simulator numbering).
    pub const EEAR: Spr = Spr(0x0030);
    /// Exception SR copy (vendor simulator numbering).
    pub const ESR: Spr = Spr(0x0040);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn register_range() {
        assert_eq!(Reg::new(31).map(Reg::index), Ok(31));
        assert_eq!(Reg::new(32), Err(EmuError::BadRegister(32)));
    }
}
