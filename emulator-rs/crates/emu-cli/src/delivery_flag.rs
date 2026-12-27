//! `--interrupt-delivery nested|vector`: how every machine this run builds delivers the timer
//! tick. `nested` is the default and the shipped behaviour; `vector` makes the executor take the real tick exception
//! (vector 5) and run the firmware's own stub. The flag overrides the profile's `interrupt.delivery` on the in-memory
//! board only (no profile file is edited); boards without a tick handler ignore it.

use clap::{Args, ValueEnum};
use emu_machine::{Board, Delivery};
use std::sync::atomic::{AtomicU8, Ordering};

/// The two delivery modes. `nested`: the stock handler runs as a nested call on a saved register copy (the default).
/// `vector`: the executor takes vector 5 and the firmware's stub runs (opt-in; ticks per instruction differ).
/// (No per-variant help text: that would switch every subcommand's `--help` to the long layout.)
#[derive(ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum DeliveryMode {
    Nested,
    Vector,
}

/// The flag (global: valid on every command that builds a machine).
#[derive(Args, Debug, Clone, Copy, Default)]
pub struct DeliveryArgs {
    /// How the 1 ms timer interrupt reaches the firmware: nested calls its handler directly, vector takes the
    /// real exception. Default: what the board profile says, nested if it says nothing.
    #[arg(long, global = true, value_enum, value_name = "MODE")]
    pub interrupt_delivery: Option<DeliveryMode>,
}

const NESTED: u8 = 1;
const VECTOR: u8 = 2;
static MODE: AtomicU8 = AtomicU8::new(0);

/// Remembers the flag of this run (called once from `main`).
pub fn set(a: DeliveryArgs) {
    MODE.store(
        match a.interrupt_delivery {
            None => 0,
            Some(DeliveryMode::Nested) => NESTED,
            Some(DeliveryMode::Vector) => VECTOR,
        },
        Ordering::Relaxed,
    );
}

/// The board with the flag applied.
pub fn apply(mut board: Board) -> Board {
    match MODE.load(Ordering::Relaxed) {
        NESTED => board.interrupt.delivery = Delivery::Nested,
        VECTOR => board.interrupt.delivery = Delivery::Vector,
        _ => {}
    }
    board
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::*;

    // One test: the mode is a process-wide static.
    #[test]
    fn flag_overrides_the_profile_and_absence_leaves_it() {
        let dell = || Board::dell().unwrap();
        set(DeliveryArgs::default());
        assert_eq!(apply(dell()).interrupt.delivery, Delivery::Nested);
        set(DeliveryArgs { interrupt_delivery: Some(DeliveryMode::Vector) });
        assert_eq!(apply(dell()).interrupt.delivery, Delivery::Vector);
        let mut vector = dell();
        vector.interrupt.delivery = Delivery::Vector;
        set(DeliveryArgs { interrupt_delivery: Some(DeliveryMode::Nested) });
        assert_eq!(apply(vector).interrupt.delivery, Delivery::Nested);
        set(DeliveryArgs::default());
    }
}
