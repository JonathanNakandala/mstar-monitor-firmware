//! `--no-pm-peer` and `--pm-peer-evidence-only`: the boards that have a `pm_peer` profile group (KTC
//! M27P20P, Cooler Master GP27U) get their PM 8051 and front-end chip attached when the machine is built. These two global
//! flags select the old behaviour (the profile's `mailbox-hello` stub) or the front end without the assumed
//! acknowledgements of posted requests. Other boards ignore both.

use clap::Args;
use emu_machine::Board;
use std::sync::atomic::{AtomicU8, Ordering};

/// The flags (global: valid on every command).
#[derive(Args, Debug, Clone, Copy, Default)]
pub struct PmPeerArgs {
    /// KTC M27P20P and Cooler Master GP27U: do not run the standby processor beside the main one.
    #[arg(long, global = true)]
    pub no_pm_peer: bool,
    /// KTC M27P20P and Cooler Master GP27U: run it, but leave out the answers of the second chip that are assumed.
    #[arg(long, global = true, conflicts_with = "no_pm_peer")]
    pub pm_peer_evidence_only: bool,
}

const OFF: u8 = 1;
const EVIDENCE_ONLY: u8 = 2;
static MODE: AtomicU8 = AtomicU8::new(0);

/// Remembers the flags of this run (called once from `main`).
pub fn set(a: PmPeerArgs) {
    MODE.store(
        if a.no_pm_peer {
            OFF
        } else if a.pm_peer_evidence_only {
            EVIDENCE_ONLY
        } else {
            0
        },
        Ordering::Relaxed,
    );
}

/// The board with the flags applied.
pub fn apply(board: Board) -> Board {
    match MODE.load(Ordering::Relaxed) {
        OFF => board.without_pm_peer(),
        EVIDENCE_ONLY => board.pm_peer_evidence_only(),
        _ => board,
    }
}

/// Prints the machine's one-line PM peer note on stderr (boards without the group print nothing).
pub fn report(m: &emu_machine::Machine) {
    if let Some(note) = m.pm_peer_note() {
        eprintln!("{note}");
    }
}
