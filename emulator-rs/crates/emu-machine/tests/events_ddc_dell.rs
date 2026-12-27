//! Ignored tier: a DDC message delivered by an event reaches the Dell UP2718Q firmware through interrupt 0x6e and the
//! firmware answers on its own, with and without the interrupt controller model, and with a session holding the bridge
//! read. Read-only messages only. Emulator only; skips when the dump is absent.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_machine::events::{Schedule, TxTap};
use emu_machine::*;
use emu_testkit::repo_file;

/// The bridge write routine `(xdata address, byte)` and the transmit half of the FIFO.
const TX_WRITE: u32 = 0x21_124C;
const TX_BASE: u32 = 0x4740;
const ISR: u32 = 110;

fn booted() -> Option<(Machine, Vec<u8>)> {
    let Some(image) = repo_file("firmware-library/UP2718Q-full-1.bin").and_then(|p| emu_core::dump::read(p).ok())
    else {
        eprintln!("skip: no UP2718Q dump");
        return None;
    };
    let mut m = Machine::from_board(&image, embedded(DELL_ID).unwrap()).unwrap();
    let main_loop = m.main_loop().unwrap();
    for _ in 0..200 {
        m.run_until(&[main_loop], 600_000_000).unwrap();
    }
    let snapshot = m.snapshot();
    Some((m, snapshot))
}

/// Posts `event` and runs main-loop passes until a reply has been written.
fn reply(m: &mut Machine, event: &str) -> Vec<u8> {
    let tap = TxTap::install(m, TX_WRITE, TX_BASE);
    m.post_event(event).unwrap();
    let main_loop = m.main_loop().unwrap();
    for _ in 0..50 {
        if !tap.replies().is_empty() {
            break;
        }
        m.run_until(&[main_loop], 600_000_000).unwrap();
    }
    let out = tap.replies().last().cloned().unwrap_or_default();
    tap.remove(m);
    out
}

#[test]
#[ignore = "boots the Dell dump (about 280M instructions)"]
fn the_dell_answers_a_ddc_message_delivered_as_interrupt_0x6e() {
    let Some((mut m, snapshot)) = booted() else { return };
    let plain = reply(&mut m, "ddc_get_vcp_10");
    assert_eq!(&plain[1..4], &[0x02, 0x00, 0x10], "{plain:02x?}");
    let capabilities = {
        m.restore(&snapshot).unwrap();
        reply(&mut m, "ddc_capabilities_0")
    };
    assert_eq!(capabilities.get(1), Some(&0xE3), "{capabilities:02x?}");
    // The same through the controller model: the dispatcher reads the status from it.
    m.restore(&snapshot).unwrap();
    m.enable_irq_controller();
    assert!(!m.irq_masked(ISR), "the firmware enabled its DDC source");
    assert_eq!(reply(&mut m, "ddc_get_vcp_10"), plain);
    assert!(!m.irq_pending(ISR), "the source drops after the message");
    // And with a session's hook on the bridge read, attached before and after the message.
    for late in [false, true] {
        m.detach_events();
        m.restore(&snapshot).unwrap();
        let early = (!late).then(|| Session::attach(&mut m, true).unwrap());
        m.attach_events(&Schedule::default()).unwrap();
        m.post_event("ddc_get_vcp_10").unwrap();
        let session = early.unwrap_or_else(|| Session::attach(&mut m, true).unwrap());
        let tap = TxTap::install(&mut m, TX_WRITE, TX_BASE);
        let main_loop = m.main_loop().unwrap();
        m.run_until(&[main_loop], 600_000_000).unwrap();
        m.run_until(&[main_loop], 600_000_000).unwrap();
        assert_eq!(tap.replies().last(), Some(&plain), "late = {late}");
        tap.remove(&mut m);
        session.close(&mut m);
    }
}
