//! The features of the menu that are switched on.
#![allow(dead_code, unreachable_pub)]

use super::*;

/// The features in force, as the block holds them.
#[derive(Debug, PartialEq, Eq, Clone, Copy)]
pub struct Features {
    pub master: u32,
    pub hdr: u8,
    pub tone: u8,
    /// Dimming, Response, Highlights; 0 is Auto.
    pub backlight: [u32; 3],
    pub lag: u32,
}

pub const ALL_STOCK: Features = Features { master: 0, hdr: 0, tone: 0, backlight: [0; 3], lag: 0 };

pub fn features(k: &Keys) -> Features {
    let state = symbol("state");
    Features {
        master: k.word_at(symbol("master_on")),
        hdr: k.byte(state + 4),
        tone: k.byte(state + 6),
        backlight: [0, 4, 8].map(|at| k.word_at(symbol("backlight") + at)),
        lag: k.word_at(symbol("lag_on")),
    }
}
