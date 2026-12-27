//! The opt-in 4K60 input-signal model takes the UI state byte (0x46e088) to 0x10 and keeps it there, and without the
//! signal it never gets there.
//! `#[ignore]`d: each boots to the main loop first (release: about 10 s).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::{patched_image, stock_image};
use emu_devices::inputsignal::displayport_4k60;
use emu_machine::cache::{self, BootTarget};
use emu_machine::{Machine, RunEnd, Session};
use emu_testkit::skip_unless;

const UI: u32 = 0x46_E088;
const FLAGS2: u32 = 0x46_A460;

fn booted() -> Option<Machine> {
    let flash = patched_image(&stock_image()?)?;
    Some(cache::booted(&flash, "dell-up2718q", &BootTarget::MAIN_LOOP).unwrap())
}

fn byte(m: &Machine, address: u32) -> u8 {
    m.read_memory(address, 1).unwrap()[0]
}

#[test]
#[ignore = "boots 68 million instructions and runs 12,000 ticks; run in release"]
fn with_the_signal_the_ui_state_reaches_0x10_and_stays() {
    let mut m = skip_unless!(booted());
    let mut session = Session::attach(&mut m, true).unwrap();
    m.attach_signal(&displayport_4k60());
    let mut states = Vec::new();
    for _ in 0..24 {
        assert_eq!(session.run(&mut m, 500).unwrap(), RunEnd::Time);
        states.push((session.elapsed(&mut m).unwrap(), byte(&m, UI)));
    }
    assert_eq!(byte(&m, UI), 0x10);
    assert_eq!(m.read_memory(FLAGS2, 4).unwrap(), [0; 4], "the lock cleared 0x46a460");
    // 8 (grace expired) -> 0x12 (OSD page still open) -> 0x10 (OSD closed); never a no-signal state
    assert!(states.iter().all(|(_, s)| ![3, 2, 4, 6, 0x80].contains(s)), "{states:?}");
    assert!(states.iter().filter(|(t, _)| *t > 8_000).all(|(_, s)| *s == 0x10), "{states:?}");
}

#[test]
#[ignore = "boots 68 million instructions and runs 12,000 ticks; run in release"]
fn without_the_signal_the_ui_state_never_reaches_0x10_again() {
    let mut m = skip_unless!(booted());
    let mut session = Session::attach(&mut m, true).unwrap();
    assert_eq!(session.run(&mut m, 12_000).unwrap(), RunEnd::Time);
    assert_ne!(byte(&m, UI), 0x10, "the baseline of the trace: 8, then 3, then 2");
}
