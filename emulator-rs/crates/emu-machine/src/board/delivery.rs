//! `interrupt.delivery` (additive field of `emu.board/1`): how the machine delivers the timer tick.

use super::json::{Obj, Res};

/// How a tick reaches the firmware.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Delivery {
    /// The default and the meaning of an absent field: the stock handler runs as a nested call on a saved register copy.
    #[default]
    Nested,
    /// Opt-in: the executor takes the real tick exception (vector 5, EPCR, ESR, live SR) and the firmware's own stub runs.
    Vector,
}

impl Delivery {
    /// The profile spelling.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::Nested => "nested",
            Self::Vector => "vector",
        }
    }

    /// Reads `$.interrupt.delivery`: absent or null is [`Delivery::Nested`]; `"nested"` and `"vector"` are accepted.
    pub(crate) fn of(o: &Obj) -> Res<Self> {
        match o.get("delivery") {
            None | Some(serde_json::Value::Null) => Ok(Self::Nested),
            Some(v) => match v.as_str() {
                Some("nested") => Ok(Self::Nested),
                Some("vector") => Ok(Self::Vector),
                _ => Err("$.interrupt.delivery: expected \"nested\" or \"vector\"".into()),
            },
        }
    }
}

/// The profile digest of the boot cache hashes the `Debug` text of the board, so the nested default prints exactly the
/// fields it had before (no cache key of an existing profile changes); only `vector` adds the field.
impl std::fmt::Debug for super::Interrupt {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let mut d = f.debug_struct("Interrupt");
        d.field("handler", &self.handler)
            .field("tick_word", &self.tick_word)
            .field("sr_mask", &self.sr_mask)
            .field("instructions_per_tick", &self.instructions_per_tick)
            .field("return_address", &self.return_address)
            .field("budget", &self.budget);
        if self.delivery != Delivery::Nested {
            d.field("delivery", &self.delivery);
        }
        d.finish()
    }
}
